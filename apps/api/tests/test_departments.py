"""Departments: storing systems, reading their sheets and weekly scores (fake sheet reader, sample grids)."""
import asyncio
from datetime import date

import pytest
from test_fms_layout import LAYOUT_A, LAYOUT_B

from app import db, departments as dp, fms_layout, store
from app.errors import ToolInputError

pytestmark = pytest.mark.db

TODAY = date(2026, 12, 10)  # Thursday; headline week = Mon 30 Nov - Sun 6 Dec
WEEK = date(2026, 11, 30)
ADMIN = "boss@bhaskarsilkmills.in"


def run(coro):
    return asyncio.run(coro)


@pytest.fixture(scope="module", autouse=True)
def _close_pool():
    yield
    db.close()  # reopened on next use; closing here keeps interpreter shutdown quiet


@pytest.fixture
def sheets(monkeypatch):
    store.init()
    dp.init()
    for t in ("dept_systems", "departments"):
        db.execute(f"DELETE FROM {t}")
    for t in ("dept_stage_jobs", "dept_weekly_scores"):
        db.execute(f"DELETE FROM warehouse.{t}")
    grids = {"SA": LAYOUT_A, "SB": LAYOUT_B}

    async def reader(system):
        g = grids[system["spreadsheet_id"]]
        if isinstance(g, Exception):
            raise g
        return [list(r) for r in g]

    monkeypatch.setattr(dp, "READER", reader)

    monkeypatch.setattr(dp, "TABS", _no_tabs)
    monkeypatch.setattr(dp, "_today", lambda: TODAY)
    return grids


def add_fms(dept_id, sid, name):
    grid = LAYOUT_A if sid == "SA" else LAYOUT_B
    return dp.add_system(dept_id, name=name, kind="fms", source="shared", spreadsheet_id=sid, tab="",
                         layout=fms_layout.detect(grid), added_by=ADMIN)


def roll(dept_id, week=WEEK, system_id="", doer=""):
    r = db.rows("SELECT * FROM warehouse.dept_weekly_scores WHERE department_id=%s AND week_start=%s "
                "AND system_id=%s AND doer=%s", (dept_id, week, system_id, doer))
    return r[0] if r else None


def test_refresh_writes_jobs_and_scores(sheets):
    d = dp.add_department("Production")
    s = add_fms(d["id"], "SA", "Order FMS")
    out = run(dp.refresh_system(s["id"]))
    assert out["ok"]
    assert db.rows("SELECT COUNT(*) AS n FROM warehouse.dept_stage_jobs WHERE system_id=%s", (s["id"],))[0]["n"] == 4
    r = roll(d["id"])
    assert (r["planned"], r["done"], r["done_on_time"]) == (4, 2, 1)
    assert (r["late"], r["pending"], r["score_pct"]) == (1, 2, -62.5)
    assert r["department"] == "Production"
    weeks = db.rows("SELECT DISTINCT week_start FROM warehouse.dept_weekly_scores WHERE department_id=%s", (d["id"],))
    assert len(weeks) == dp.WEEKS_KEPT


def test_department_rollup_pooled(sheets):
    d = dp.add_department("Production")
    a, b = add_fms(d["id"], "SA", "Order FMS"), add_fms(d["id"], "SB", "Spare FMS")
    run(dp.refresh_all())
    r = roll(d["id"])
    assert (r["planned"], r["done"], r["done_on_time"]) == (6, 3, 2)
    assert r["score_pct"] == -58.33
    assert roll(d["id"], system_id=a["id"])["score_pct"] == -62.5
    assert roll(d["id"], system_id=b["id"])["score_pct"] == -50.0
    assert roll(d["id"], doer="CRM team")["planned"] == 3


def test_one_bad_sheet_keeps_others(sheets):
    d = dp.add_department("Production")
    a, b = add_fms(d["id"], "SA", "Order FMS"), add_fms(d["id"], "SB", "Spare FMS")
    run(dp.refresh_all())
    sheets["SA"] = ToolInputError("Sheet nahi khuli")
    grid_b = [list(r) for r in LAYOUT_B]
    grid_b[7][6] = "05/12/2026"  # STEP 2 now done
    sheets["SB"] = grid_b
    out = run(dp.refresh_all())
    assert out[a["id"]]["ok"] is False and out[b["id"]]["ok"] is True
    sys_a = db.rows("SELECT * FROM dept_systems WHERE id=%s", (a["id"],))[0]
    assert "Sheet nahi khuli" in sys_a["last_error"]
    assert db.rows("SELECT COUNT(*) AS n FROM warehouse.dept_stage_jobs WHERE system_id=%s", (a["id"],))[0]["n"] == 4
    assert roll(d["id"], system_id=b["id"])["done"] == 2


def test_layout_change_flagged(sheets):
    d = dp.add_department("Production")
    a = add_fms(d["id"], "SA", "Order FMS")
    run(dp.refresh_system(a["id"]))
    sheets["SA"] = [r[:3] + [""] + r[3:] for r in LAYOUT_A]
    out = run(dp.refresh_system(a["id"]))
    assert out["ok"] is False
    assert db.rows("SELECT last_error FROM dept_systems WHERE id=%s", (a["id"],))[0]["last_error"] == dp.LAYOUT_CHANGED
    assert db.rows("SELECT COUNT(*) AS n FROM warehouse.dept_stage_jobs WHERE system_id=%s", (a["id"],))[0]["n"] == 4


def test_jobs_drilldown_matches_counts(sheets):
    d = dp.add_department("Production")
    add_fms(d["id"], "SA", "Order FMS")
    run(dp.refresh_all())
    got = dp.jobs(d["id"], doer="crm  team ", week=WEEK)
    assert len(got) == roll(d["id"], doer="CRM team")["planned"] == 3
    late = dp.jobs(d["id"], late=True)
    assert [(j["row_no"], j["stage"], j["delay_days"]) for j in late] == [(7, "S2 - Dispatch", 6), (9, "S1 - CRR", 5)]
    assert late[0]["link"] == "https://docs.google.com/spreadsheets/d/SA/edit"


def test_link_kind_not_scored(sheets):
    d = dp.add_department("MDO")
    s = dp.add_system(d["id"], name="MIS Scoring report", kind="link", link="https://lookerstudio.google.com/x",
                      added_by=ADMIN)
    out = run(dp.refresh_all())
    assert s["id"] not in out
    card = dp.overview()["departments"][0]
    assert card["systems"] == 1 and card["scored_systems"] == 0 and card["grade"] == ["none", "—"]


def test_add_system_validates(sheets):
    d = dp.add_department("Production")
    with pytest.raises(ValueError):
        dp.add_system(d["id"], name="x", kind="fms", source="shared", spreadsheet_id="SA", added_by=ADMIN)  # no layout
    with pytest.raises(ValueError):
        dp.add_system(d["id"], name="x", kind="link", added_by=ADMIN)  # no link
    with pytest.raises(ValueError):
        dp.add_system("nope", name="x", kind="link", link="https://x", added_by=ADMIN)


def test_overview_summary(sheets):
    prod, store_ = dp.add_department("Production"), dp.add_department("Store")
    add_fms(prod["id"], "SA", "Order FMS")
    grid_b = [list(r) for r in LAYOUT_B]
    grid_b[7][6] = "4/12/2026"
    sheets["SB"] = grid_b
    add_fms(store_["id"], "SB", "Spare FMS")
    run(dp.refresh_all())
    ov = dp.overview()
    assert ov["week"] == WEEK.isoformat()
    assert [c["name"] for c in ov["departments"]] == ["Production", "Store"]
    prod_card = ov["departments"][0]
    assert prod_card["grade"] == ["red", "Poor"] and prod_card["late_now"] == 2 and len(prod_card["history"]) == 4
    assert [d["name"] for d in ov["summary"]["worst"]] == ["Production", "Store"]
    assert [(j["row_no"], j["delay_days"]) for j in ov["summary"]["stuck"]] == [(7, 6), (9, 5)]
    assert ov["summary"]["biggest_drop"] is None  # no earlier week had work


def test_department_detail(sheets):
    d = dp.add_department("Production")
    add_fms(d["id"], "SA", "Order FMS")
    run(dp.refresh_all())
    det = dp.department_detail(d["id"])
    assert det["name"] == "Production" and det["score"]["planned"] == 4
    assert [x["doer"] for x in det["doers"]] == ["Store Team", "CRM team"]  # worst first
    assert det["systems"][0]["late_now"] == 2 and det["systems"][0]["last_error"] == ""


def test_delete_department_removes_rows(sheets):
    d = dp.add_department("Production")
    add_fms(d["id"], "SA", "Order FMS")
    run(dp.refresh_all())
    dp.delete_department(d["id"])
    assert not db.rows("SELECT 1 FROM dept_systems")
    assert not db.rows("SELECT 1 FROM warehouse.dept_stage_jobs")
    assert not db.rows("SELECT 1 FROM warehouse.dept_weekly_scores")


def test_settings_validation(sheets):
    assert dp.get_settings() == {"week_start": 0, "yellow": -10, "red": -25}
    dp.save_settings({"week_start": 6, "yellow": -15, "red": -30})
    assert dp.get_settings()["week_start"] == 6
    for bad in ({"week_start": 7}, {"yellow": -30, "red": -10}, {"yellow": 5}):
        with pytest.raises(ValueError):
            dp.save_settings({**dp.get_settings(), **bad})
    dp.save_settings({"week_start": 0, "yellow": -10, "red": -25})


def test_setup_system_after_import(sheets):
    d = dp.add_department("Production")
    s = dp.add_system(d["id"], name="Order FMS", kind="link", spreadsheet_id="SA", added_by=ADMIN)
    assert s["kind"] == "link"
    out = run(dp.setup_system(s["id"], source="shared", spreadsheet_id="SA", tab="",
                              layout=fms_layout.detect(LAYOUT_A)))
    assert out["ok"]
    assert dp._system(s["id"])["kind"] == "fms"
    assert roll(d["id"])["planned"] == 4


def test_not_rolled_out_not_scored(sheets):
    d = dp.add_department("Production")
    s = dp.add_system(d["id"], name="Order FMS", kind="fms", spreadsheet_id="SA", layout=fms_layout.detect(LAYOUT_A),
                      added_by=ADMIN, status="Hold")
    assert run(dp.refresh_system(s["id"]))["skipped"]
    run(dp.refresh_all())
    assert db.rows("SELECT COUNT(*) AS n FROM warehouse.dept_stage_jobs")[0]["n"] == 0


async def _no_tabs(system):
    """No tab list in tests that do not need it: the skill is drafted without a Rules flow."""
    raise LookupError("no tabs in this test")


def test_weak_spots_over_one_and_four_weeks(sheets):
    d = dp.add_department("Production")
    a, b = add_fms(d["id"], "SA", "Order FMS"), add_fms(d["id"], "SB", "Spare FMS")
    run(dp.refresh_all())
    out = dp.weak_spots(weeks=1, min_jobs=1)
    assert (out["week"], out["start"], out["end"]) == (WEEK.isoformat(), WEEK.isoformat(), "2026-12-06")
    assert [(s["system"], s["score_pct"]) for s in out["systems"]] == [("Order FMS", -62.5), ("Spare FMS", -50.0)]
    top = out["systems"][0]
    assert (top["department"], top["department_id"], top["system_id"]) == ("Production", d["id"], a["id"])
    assert (top["grade"][0], top["late_now"]) == ("red", 2)
    assert ("CRM team", "Order FMS", 3) in [(r["doer"], r["system"], r["planned"]) for r in out["system_doers"]]
    crm = next(x for x in out["doers"] if x["doer"] == "CRM team")
    assert crm["department"] == "Production" and crm["systems"][0]["system"] == "Order FMS"
    four = dp.weak_spots(weeks=4)
    assert four["start"] == "2026-11-09" and four["systems"][0]["planned"] == 4
    assert four["system_doers"] == [] and four["few"] > 0  # every doer has fewer than 5 jobs
    assert dp.weak_spots(only=set())["systems"] == []
    assert dp.weak_spots(only={d["id"]})["systems"] != []
    for bad in (-1, 9):
        with pytest.raises(ValueError):
            dp.weak_spots(weeks=bad)


def test_jobs_cover_several_weeks_and_one_stage(sheets):
    d = dp.add_department("Production")
    add_fms(d["id"], "SA", "Order FMS")
    run(dp.refresh_all())
    first = "2026-11-09"
    assert dp.jobs(d["id"], week=first) == []
    assert len(dp.jobs(d["id"], week=first, weeks=4)) == 4
    s2 = dp.jobs(d["id"], stage="S2 - Dispatch")
    assert [j["stage"] for j in s2] == ["S2 - Dispatch"]


def test_a_sheet_error_is_written_for_people_not_for_the_ai(sheets):
    d = dp.add_department("Production")
    s = add_fms(d["id"], "SA", "Order FMS")
    sheets["SA"] = ToolInputError("This file is not in the shared BSM AI folder (or the id is wrong). Look up the id with drive_list.")
    assert run(dp.refresh_system(s["id"]))["error"] == "This file is not in the shared BSM AI folder (or the id is wrong)."
    assert "drive_list" not in db.rows("SELECT last_error FROM dept_systems WHERE id=%s", (s["id"],))[0]["last_error"]
