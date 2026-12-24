"""FMS panel: a written skill per system, drafted from its confirmed sheet layout (sample grids only)."""
import asyncio
from pathlib import Path

import pytest
from test_fms_layout import LAYOUT_A, LAYOUT_B

from app import db, departments as dp, fms_layout, fms_skill, store

ADMIN = "boss@bhaskarsilkmills.in"


def test_draft_layout_a():
    text = fms_skill.draft("Order FMS", "Production", "Orders", fms_layout.detect(LAYOUT_A), LAYOUT_A)
    assert "Order FMS" in text and "Production" in text and "Orders" in text
    assert "1. S1 - CRR — doer: CRM team" in text
    assert "2. S2 - Dispatch — doer: Store Team" in text
    assert "What: Orders" in text and "How: ERP" in text
    assert "-(Pending + Late / 2) / Planned x 100" in text
    assert "do not add up daily rows" in text


def test_draft_layout_b():
    text = fms_skill.draft("Spare FMS", "Store", "", fms_layout.detect(LAYOUT_B), LAYOUT_B)
    assert "doer: Store Team" in text and "doer: Purchase Team" in text
    assert "What: Raise indent" in text and "How: Phone" in text and "When: 2" in text
    assert "Plan column: Planned" in text


RULES = [["Key", "Stage", "Status", "Next Stage"],
         ["S1|DONE", "S1", "DONE", "S2"],
         ["S1|PAYMENT ISSUE", "S1", "PAYMENT ISSUE", "CLOSED"],
         ["", "", "", ""],
         ["S2|DONE", "S2", "DONE", "CLOSED"]]


def test_read_rules():
    assert fms_skill.read_rules(RULES) == [
        {"stage": "S1", "status": "DONE", "next": "S2"},
        {"stage": "S1", "status": "PAYMENT ISSUE", "next": "CLOSED"},
        {"stage": "S2", "status": "DONE", "next": "CLOSED"},
    ]
    assert fms_skill.read_rules([["a", "b"], ["c", "d"]]) == []


def test_draft_with_rules_and_final_status():
    text = fms_skill.draft("Order FMS", "Production", "FMS", fms_layout.detect(LAYOUT_A), LAYOUT_A,
                           rules=fms_skill.read_rules(RULES))
    assert "## Flow (Rules tab)" in text
    assert "- S1 with PAYMENT ISSUE → CLOSED" in text
    assert "Final Status" in text and "CLOSED at" in text


@pytest.fixture(scope="module", autouse=True)
def _close_pool():
    yield
    db.close()


@pytest.fixture
def sheets(monkeypatch):
    store.init()
    dp.init()
    for t in ("dept_systems", "departments"):
        db.execute(f"DELETE FROM {t}")
    db.execute("DELETE FROM skills WHERE id LIKE 'sys-%%'")

    async def reader(system):
        return [list(r) for r in LAYOUT_A]

    monkeypatch.setattr(dp, "READER", reader)

    monkeypatch.setattr(dp, "TABS", _no_tabs)


def setup(dept="Production"):
    d = dp.add_department(dept)
    s = dp.add_system(d["id"], name="Order FMS", kind="link", spreadsheet_id="SA", added_by=ADMIN)
    asyncio.run(dp.setup_system(s["id"], source="shared", spreadsheet_id="SA", tab="Orders",
                                layout=fms_layout.detect(LAYOUT_A)))
    return s


@pytest.mark.db
def test_setup_saves_skill(sheets):
    s = setup()
    sk = store.get_skill(f"sys-{s['id']}")
    assert sk and sk["name"] == "Order FMS"
    assert sk["description"] == "Order FMS (Production): stages, doers and how the score is worked out"
    assert "CRM team" in sk["content"]


@pytest.mark.db
def test_edited_skill_survives_redraft(sheets):
    s = setup()
    db.execute("UPDATE skills SET content='mera likha', edited=1 WHERE id=%s", (f"sys-{s['id']}",))
    dp.save_system_skill(s["id"], LAYOUT_A)
    assert store.get_skill(f"sys-{s['id']}")["content"] == "mera likha"


@pytest.mark.db
def test_remove_system_removes_skill(sheets):
    s = setup()
    dp.remove_system(s["id"])
    assert store.get_skill(f"sys-{s['id']}") is None


def test_fms_skill_points_to_system_skills():
    text = (Path(__file__).parents[1] / "skills" / "fms.md").read_text(encoding="utf-8")
    assert "sys-" in text


@pytest.mark.db
def test_system_skills_listed_short_in_prompt(sheets):
    from app import orchestrator
    s = setup()
    text = orchestrator._skills_section({"id": "agent"})
    line = next(ln for ln in text.splitlines() if f"sys-{s['id']}" in ln)
    assert "Order FMS" in line and "Production" in line
    assert "stages, doers aur score" not in line
    assert len(line) <= 60


async def _no_tabs(system):
    """No tab list in tests that do not need it: the skill is drafted without a Rules flow."""
    raise LookupError("no tabs in this test")


def test_draft_says_what_the_dashboard_says():
    """The row names stand inside the first block here, and the When row has none: the chat still knows how and by when."""
    values = [["", "", "What", "Check the lot", "", "", "Send it", "", ""], ["", "", "Who", "Asha", "", "", "Ramesh", "", ""],
              ["", "", "How", "By phone", "", "", "By courier", "", ""], ["", "", "", 0.46875, "", "", 3, "", ""],
              ["Date", "Lot No", "", "Plan", "Actual", "Status", "Plan", "Actual", "Status"], ["2026-12-01", "L1", "", "2026-12-02", "", "", "", "", ""]]
    text = fms_skill.draft("Lots", "Store", "FMS", fms_layout.detect(values), values)
    assert "1. Check the lot — doer: Asha\n   - How: By phone\n   - When: by 11:15\n" in text
    assert "   - How: By courier\n   - When: 3 days\n" in text and "What: Check the lot" not in text


def test_draft_of_a_tab_that_lost_its_headings_still_works():
    text = fms_skill.draft("Lots", "Store", "FMS", {"header_row": 9, "data_row": 10, "key_cols": [], "stages": [
        {"name": "Send", "plan_col": 3, "actual_col": 4, "status_col": None, "doer": "Asha", "doer_col": None}]}, [["x"]])
    assert "1. Send — doer: Asha" in text
