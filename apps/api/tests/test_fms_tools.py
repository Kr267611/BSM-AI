"""The FMS Bot's chat tools (Ask FMS): systems, scores over weeks, weak spots, scoring rules, sheet rows, refresh.

Sample sheet LAYOUT_A (test_fms_layout): label row 5, header row 6, jobs from row 7; four stage-jobs in the week of
30 Nov 2026: CRM team has three at S1 - CRR, Store Team one at S2 - Dispatch."""
import asyncio
from datetime import date

import pytest
from test_fms_layout import LAYOUT_A

from app import access, db, departments as dp, fms_chat, fms_layout, fms_lock, tools
from app.access import Person
from app.errors import ToolInputError

pytestmark = pytest.mark.db

TODAY = date(2026, 12, 10)
ADMIN = "boss@bhaskarsilkmills.in"


@pytest.fixture
def fms(monkeypatch):
    for t in ("dept_systems", "departments"):
        db.execute(f"DELETE FROM {t}")
    for t in ("dept_stage_jobs", "dept_weekly_scores"):
        db.execute(f"DELETE FROM warehouse.{t}")
    db.execute("DELETE FROM skills WHERE id LIKE 'sys-%%'")

    async def reader(system):
        return [list(r) for r in LAYOUT_A]

    async def tabs(system):
        return ["FMS"]

    monkeypatch.setattr(dp, "READER", reader)
    monkeypatch.setattr(dp, "TABS", tabs)
    monkeypatch.setattr(dp, "_today", lambda: TODAY)
    prod, other = dp.add_department("Production"), dp.add_department("Store")
    out = {"prod": prod["id"], "other": other["id"]}
    for key, dept, name in (("order", prod, "Order FMS"), ("spare", other, "Spare FMS")):
        s = dp.add_system(dept["id"], name=name, kind="fms", source="shared", spreadsheet_id="SA", tab="FMS",
                          layout=fms_layout.detect(LAYOUT_A), added_by=ADMIN)
        asyncio.run(dp.first_read(s["id"]))
        out[key] = s["id"]
    token = access.CURRENT.set(Person("ramesh@bhaskarsilkmills.in", False, {"chat": "view", "fms": "view"}, (prod["id"],)))
    yield out
    access.CURRENT.reset(token)


def be(modules, departments=()):
    access.CURRENT.set(Person("ramesh@bhaskarsilkmills.in", False, modules, tuple(departments)))


def names():
    return {t.spec.name for t in tools.enabled_tools()}


READ_TOOLS = {"fms_systems", "fms_scores", "fms_weak_spots", "fms_scoring", "fms_sheet_rows"}


def test_tools_offered_to_everyone_with_fms(fms):
    assert READ_TOOLS <= names() and "fms_refresh" not in names()
    be({"chat": "view", "fms": "edit"}, ["*"])
    assert READ_TOOLS | {"fms_refresh"} <= names()
    be({"chat": "view"})
    assert not names() & (READ_TOOLS | {"fms_refresh"})
    assert tools.module_for(tools.FMS_TOOLS["fms_refresh"]) == ("fms", "edit")


def test_systems_only_own_departments_with_state_and_stages(fms):
    got = fms_chat.fms_systems({})["systems"]
    assert [(s["name"], s["department"], s["state"]) for s in got] == [("Order FMS", "Production", "Connected")]
    assert [(st["name"], st["doer"]) for st in got[0]["stages"]] == [("S1 - CRR", "CRM team"), ("S2 - Dispatch", "Store Team")]
    assert "SA" in got[0]["link"] and got[0]["tab"] == "FMS" and got[0]["last_error"] == ""
    assert fms_chat.fms_systems({"query": "spare"})["systems"] == []
    be({"chat": "view", "fms": "view"}, ["*"])
    assert [s["name"] for s in fms_chat.fms_systems({"query": "spare"})["systems"]] == ["Spare FMS"]


def test_scores_for_a_system_over_several_weeks(fms):
    s = fms_chat.fms_scores({"system": "order fms", "weeks": 4})
    assert (s["system"], s["start"], s["end"]) == ("Order FMS", "2026-11-09", "2026-12-06")
    assert (s["score"]["planned"], s["score"]["score_pct"]) == (4, -62.5)
    assert ("CRM team", 3) in [(d["doer"], d["planned"]) for d in s["doers"]]
    assert {x["stage"] for x in s["stages"]} == {"S1 - CRR", "S2 - Dispatch"}
    jobs = fms_chat.fms_scores({"system": "Order FMS", "show": "jobs", "weeks": 4, "stage": "S1 - CRR"})
    assert jobs["jobs"] == 3 and {j["stage"] for j in jobs["rows"]} == {"S1 - CRR"}
    one = fms_chat.fms_scores({"department": "Production", "weeks": 4})
    assert one["score"]["planned"] == 4 and one["systems"][0]["system"] == "Order FMS"
    for bad in ({"system": "Spare FMS"}, {"weeks": 9}):
        with pytest.raises(ToolInputError) as e:
            fms_chat.fms_scores(bad)
        assert "Spare" not in str(e.value) or "weeks" in str(e.value)


def test_the_month_is_asked_with_no_weeks(fms):
    """What a person sees who filters the sheet by its month, up to yesterday."""
    first, last = dp.period(0, None, dp._today())[1:]
    for args in ({"system": "Order FMS"}, {"department": "Production"}, {}, {"show": "systems"}, {"show": "doers"}):
        out = fms_chat.fms_scores({**args, "weeks": 0})
        assert (out["weeks"], out["start"], out["end"]) == (0, first.isoformat(), last.isoformat()), args
    want = fms_chat.fms_scores({"system": "Order FMS", "weeks": 0})["score"]["planned"]
    assert fms_chat.fms_scores({"system": "Order FMS", "show": "jobs", "weeks": 0})["jobs"] == want > 0
    assert fms_chat.fms_weak_spots({"weeks": 0})["start"] == first.isoformat()
    for args in ({}, {"show": "systems"}, {"show": "doers"}, {"system": "Order FMS"}):
        with pytest.raises(ToolInputError, match="No day of this month is over yet"):
            fms_chat.fms_scores({**args, "weeks": 0, "week": "2099-01-01"})


def test_weak_spots_gives_weakest_and_best(fms):
    out = fms_chat.fms_weak_spots({"weeks": 1, "min_jobs": 1})
    assert [s["system"] for s in out["systems"]] == ["Order FMS"]
    assert out["weakest_doers"][0]["doer"] == "Store Team" and out["best_doers"][0]["doer"] == "CRM team"
    assert [d["department"] for d in out["departments"]] == ["Production"]
    assert fms_chat.fms_weak_spots({"weeks": 1})["weakest_doers"] == []  # fewer than 5 jobs each


def test_scoring_explains_formula_settings_and_system(fms):
    out = fms_chat.fms_scoring({})
    assert "-(Pending + Late / 2) / Planned x 100" in out["formula"]
    assert (out["settings"]["week_starts"], out["settings"]["yellow_below"], out["settings"]["red_below"]) == ("Monday", -10, -25)
    assert out["min_jobs_for_doer_lists"] == 5
    sys = fms_chat.fms_scoring({"system": "Order FMS"})["system"]
    assert sys["name"] == "Order FMS" and "S1 - CRR" in sys["skill"]
    with pytest.raises(ToolInputError):
        fms_chat.fms_scoring({"system": "Spare FMS"})


class FakeSheet:
    def __init__(self):
        self.asked = []

    async def get(self, sid, ranges):
        self.asked.append((sid, ranges))
        out = []
        for r in ranges:
            a, b = (int(x) for x in r.split("!")[1].split(":"))
            values = [list(map(str, LAYOUT_A[i - 1])) for i in range(a, b + 1)]
            formulas = [list(row) for row in values]
            if a <= 7 <= b:
                formulas[7 - a][4] = "=A7+1"
            out.append({"range": r, "values": values, "formulas": formulas})
        return {"ranges": out}


def test_sheet_rows_give_values_and_formulas(fms, monkeypatch):
    sheet = FakeSheet()
    monkeypatch.setattr(fms_chat, "sheet_io", lambda system: sheet)
    out = asyncio.run(fms_chat.fms_sheet_rows({"system": "Order FMS", "rows": [7]}))
    assert sheet.asked == [("SA", ["'FMS'!5:6", "'FMS'!7:7"])]
    plan = next(c for c in out["columns"] if c["col"] == "E")
    assert plan["header"] == "Plan" and plan["above"] == "S1 - CRR - CRM team"
    e7 = next(c for c in out["rows"][0]["cells"] if c["col"] == "E")
    assert out["rows"][0]["row"] == 7 and e7["value"] == "02/12/2026" and e7["formula"] == "=A7+1"
    assert "formula" not in next(c for c in out["rows"][0]["cells"] if c["col"] == "B")
    for bad in ({"system": "Spare FMS", "rows": [7]}, {"system": "Order FMS", "rows": list(range(7, 40))},
                {"system": "Order FMS", "rows": []}):
        with pytest.raises(ToolInputError):
            asyncio.run(fms_chat.fms_sheet_rows(bad))


def test_refresh_reads_the_sheet_again(fms):
    out = asyncio.run(fms_chat.fms_refresh({"system": "Order FMS"}))
    assert out["ok"] is True and out["system"] == "Order FMS"
    with pytest.raises(ToolInputError):
        asyncio.run(fms_chat.fms_refresh({"system": "Spare FMS"}))


def test_fms_bot_upgraded_to_the_fms_tools():
    from app import store
    old_text = store.BOT_TEXT["fms"][0]
    for saved in (store.OLD_FMS_INSTRUCTIONS, store.PREVIOUS_FMS_INSTRUCTIONS):
        store.init()
        store.execute("UPDATE bots SET instructions=%s, description=%s WHERE id='fms'", (saved, "FMS sheet: pending steps, "
                      "late doers, follow-ups and reminders."))
        store.init()
        bot = store.rows("SELECT instructions, description, starters FROM bots WHERE id='fms'")[0]
        assert bot["instructions"] == store.FMS_INSTRUCTIONS and bot["description"] == old_text
    for name in ("fms_systems", "fms_scores", "fms_weak_spots", "fms_scoring", "fms_sheet_rows", "sheet_edit_preview"):
        assert name in store.FMS_INSTRUCTIONS
    assert "fms_tasks" not in store.FMS_INSTRUCTIONS  # the old sample table
    assert "Which doers are weakest in each department?" in bot["starters"]
    store.execute("UPDATE bots SET instructions='my own' WHERE id='fms'")
    store.init()
    assert store.rows("SELECT instructions FROM bots WHERE id='fms'")[0]["instructions"] == "my own"
    store.execute("UPDATE bots SET instructions=%s WHERE id='fms'", (store.FMS_INSTRUCTIONS,))


def test_one_week_scores_also_say_the_score_at_week_close(fms):
    fms_lock.lock(date(2026, 11, 30), "Roll out")
    db.execute("UPDATE warehouse.dept_stage_jobs SET actual_date='2026-12-06' WHERE actual_date IS NULL")  # typed in after the lock
    s = fms_chat.fms_scores({"department": "Production"})
    assert (s["score"]["score_pct"], s["at_week_close"]["score_pct"]) == (-37.5, -62.5)
    assert fms_chat.fms_scores({"system": "Order FMS"})["at_week_close"]["score_pct"] == -62.5
    assert fms_chat.fms_scores({"department": "Production", "doer": "store team"})["at_week_close"]["score_pct"] == -100.0
    assert fms_chat.fms_scores({})["departments"][0]["at_week_close"] == -62.5
    assert "at_week_close" not in fms_chat.fms_scores({"department": "Production", "weeks": 4})


def test_bot_does_not_promise_whatsapp_messages():
    from app import store
    assert "Reminders tab" in store.FMS_INSTRUCTIONS and "WhatsApp tool (with approval)" not in store.FMS_INSTRUCTIONS
    store.init()
    store.execute("UPDATE bots SET instructions=%s WHERE id='fms'", (store.FMS_INSTRUCTIONS_2026_12_21,))
    store.init()
    assert store.get_bot("fms")["instructions"] == store.FMS_INSTRUCTIONS


def test_weak_doers_of_one_system(fms):
    out = fms_chat.fms_weak_spots({"system": "order", "weeks": 4, "min_jobs": 3})
    assert (out["system"], out["department"], out["weeks"], out["min_jobs"]) == ("Order FMS", "Production", 4, 3)
    assert [d["doer"] for d in out["weakest_doers"]] == ["CRM team"] and out["weakest_doers"][0]["planned"] == 3
    assert out["too_few_jobs"] == [{"doer": "Store Team", "planned": 1}]
    assert {"score", "stages", "late_now", "start", "end"} <= set(out)
    assert fms_chat.fms_weak_spots({"system": "Order FMS", "weeks": 4})["weakest_doers"] == []  # default: 5 jobs
    with pytest.raises(ToolInputError) as e:
        fms_chat.fms_weak_spots({"system": "Spare FMS"})  # another department's
    assert "Order FMS" in str(e.value) and "Spare" not in str(e.value)
