"""The sheet's own score against BSM AI's, read once a day and shown on the dashboard. Made-up sheets; nothing talks to Google."""
import asyncio
import time
from datetime import date

import pytest
from conftest import give_access
from test_fms_dashboard import board, panel  # noqa: F401 - panel: fixture
from test_fms_how import VIEWER, connect, sheet  # noqa: F401 - sheet: fixture
from test_fms_master_sync import ADMIN, H, env  # noqa: F401 - env: fixture
from test_fms_match import feeder

from app import db, departments as dp, dept_score as ds, fms_layout

pytestmark = pytest.mark.db


def jobs_of(sid):
    return [(r["plan_date"], r["actual_date"]) for r in db.rows("SELECT plan_date, actual_date FROM warehouse.dept_stage_jobs WHERE system_id=%s ORDER BY row_no, stage", (sid,))]


@pytest.fixture
def scored(sheet, monkeypatch):  # noqa: F811
    """The system of the other tests, with a score tab that says the same. `scored.formula`: how it copies the jobs."""
    connect(sheet)
    stages = dp.counted(dp._system(sheet.sid))[0][1]["stages"]
    sheet.formula = "={" + ";".join(f'QUERY(FMS!A7:Z90,"SELECT {fms_layout.column(s["plan_col"])}, {fms_layout.column(s["actual_col"])} WHERE A IS NOT NULL")' for s in stages) + "}"
    sheet.tabs["Data Feeder"] = feeder(jobs_of(sheet.sid))

    async def formulas(system, tabs):
        sheet.calls.append("formulas")
        return {t: [["", sheet.formula]] for t in tabs}
    monkeypatch.setattr(dp, "FORMULAS", formulas)
    sheet.calls.clear()
    return sheet


def match(env, **more):  # noqa: F811
    return board(env, **{"system": env.sid, **more})["match"]


def test_a_system_page_says_that_its_sheet_counts_the_same(scored):
    assert match(scored) is None  # not looked at yet
    assert asyncio.run(dp.match_scores()) == 1
    m = match(scored)
    assert (m["state"], m["tab"], m["reasons"]) == ("same", "Data Feeder", [])
    assert m["sheet"] == m["ours"] and m["sheet"]["planned"] == len(jobs_of(scored.sid)) and m["at"] > time.time() - 60


def test_it_is_looked_at_once_a_day_and_again_when_the_stages_change(scored):
    asyncio.run(dp.match_scores())
    scored.calls.clear()
    assert asyncio.run(dp.match_scores()) == 0 and scored.calls == []
    db.execute("UPDATE dept_methods SET match_at=%s", (time.time() - 25 * 3600,))
    assert asyncio.run(dp.match_scores()) == 1
    db.execute("UPDATE dept_systems SET layout=replace(layout, '\"stages\"', '\"x\": 1, \"stages\"') WHERE id=%s", (scored.sid,))
    assert match(scored) is None  # said about other stages
    assert asyncio.run(dp.match_scores()) == 1 and match(scored)["state"] == "same"


def test_a_difference_is_shown_with_its_reason_on_every_page(scored):
    jobs = jobs_of(scored.sid)
    scored.tabs["Data Feeder"] = feeder(jobs, helper=1, counts=(1, 0, 0, 0))
    asyncio.run(dp.match_scores())
    m = match(scored)
    assert m["state"] == "differs" and m["reasons"][0].startswith("Its columns J and K stop before the last rows")
    top = match(scored, system="")
    assert (top["same"], top["none"], top["waiting"]) == (0, 0, 0)
    assert [(r["system"], r["department"], r["sheet"]["planned"], r["reasons"]) for r in top["differs"]] == [("Order FMS", "Store", 1, m["reasons"])]
    assert match(scored, system="", department=scored.dept)["differs"] == top["differs"]
    assert match(scored, system="", department=scored.dept, doer="Asha") is None


def test_old_jobs_are_read_again_before_a_difference_is_said(scored):
    db.execute("UPDATE warehouse.dept_stage_jobs SET plan_date='2026-11-02' WHERE system_id=%s AND row_no=(SELECT min(row_no) FROM warehouse.dept_stage_jobs)", (scored.sid,))
    asyncio.run(dp.match_scores())
    assert match(scored)["state"] == "same" and scored.calls.count("FMS") == 1


def test_a_sheet_without_a_score_tab_and_one_that_does_not_open(scored, monkeypatch):
    del scored.tabs["Data Feeder"]
    asyncio.run(dp.match_scores())
    assert match(scored)["state"] == "none" and match(scored, system="")["none"] == 1

    async def broken(system):
        raise RuntimeError("Google did not open it")
    monkeypatch.setattr(dp, "TABS", broken)
    db.execute("UPDATE dept_methods SET match_at=0")
    assert asyncio.run(dp.match_scores()) == 0
    assert match(scored)["state"] == "none"  # what was known stays, and it is not asked again at once
    assert asyncio.run(dp.match_scores()) == 0 and db.rows("SELECT match_at FROM dept_methods")[0]["match_at"] > 0


def test_google_saying_too_fast_leaves_the_rest_for_the_next_time(scored, monkeypatch):
    async def busy(system):
        raise RuntimeError("Google said no (429)")
    monkeypatch.setattr(dp, "TABS", busy)
    assert asyncio.run(dp.match_scores()) == 0
    assert not db.rows("SELECT match_at FROM dept_methods WHERE match_at IS NOT NULL")


def test_check_now_reads_the_sheet_and_the_score_tab(scored):
    r = scored.post(f"/api/fms/systems/{scored.sid}/match", headers=H(ADMIN))
    assert r.status_code == 200 and r.json()["state"] == "same"
    assert "FMS" in scored.calls and "Data Feeder" in scored.calls
    assert scored.post("/api/fms/systems/nope/match", headers=H(ADMIN)).status_code == 404


def test_check_now_says_why_it_cannot(scored, monkeypatch):
    async def broken(system):
        raise ValueError("The sheet is gone")
    monkeypatch.setattr(dp, "READER", broken)
    r = scored.post(f"/api/fms/systems/{scored.sid}/match", headers=H(ADMIN))
    assert r.status_code == 400 and "The sheet is gone" in r.json()["detail"]


def test_who_may_only_look_can_see_it_but_not_ask_for_it(scored):
    asyncio.run(dp.match_scores())
    give_access([VIEWER], {"fms": "view"}, [scored.dept])
    assert board(scored, who=VIEWER, system=scored.sid)["match"]["state"] == "same"
    assert scored.post(f"/api/fms/systems/{scored.sid}/match", headers=H(VIEWER)).status_code == 403


def test_two_systems_of_one_sheet_are_counted_together(scored):
    """The score tab counts the whole sheet, also the tabs that are another system here."""
    db.execute("INSERT INTO dept_systems (id, department_id, name, kind, source, spreadsheet_id, tab, link, layout, added_by, added_at, status) "
               "SELECT 'other', department_id, 'Second FMS', kind, source, spreadsheet_id, 'Two', link, layout, added_by, added_at + 1, status FROM dept_systems WHERE id=%s", (scored.sid,))
    db.execute("INSERT INTO warehouse.dept_stage_jobs (system_id, department_id, department, system, row_no, row_key, stage, doer, plan_date, actual_date, tab) "
               "VALUES ('other', %s, 'Store', 'Second FMS', 1, 'L', %s, '', '2026-12-04', NULL, 'Two')", (scored.dept, dp.counted(dp._system("other"))[0][1]["stages"][0]["name"]))
    jobs = jobs_of(scored.sid) + [(date(2026, 12, 4), None)]
    scored.tabs["Data Feeder"] = feeder(jobs)
    scored.formula += scored.formula.replace("FMS!", "Two!")
    scored.tabs["Two"] = scored.tabs["FMS"]
    s = dp._system(scored.sid)
    asyncio.run(dp.match_score(s))
    m = match(scored)
    assert m["ours"]["planned"] == len(jobs) and m["state"] == "same" and m["together"] == 2


# ---- the company's days, and its two percentages ----------------------------------------------

def test_this_month_runs_from_the_first_to_yesterday(panel):  # noqa: F811
    out = board(panel, weeks=0)
    assert (out["start"], out["end"], out["weeks"]) == ("2026-12-01", "2026-12-09", 0)
    assert out["total"] == {**board(panel, start="2026-12-01", end="2026-12-09")["total"]}
    n = out["total"]["planned"]
    jobs = panel.get("/api/fms/jobs", params={"what": "planned", "weeks": 0}, headers=H(ADMIN)).json()
    assert n == len(jobs) == 19


def test_the_two_percentages_of_the_score_tab_stand_beside_the_score(panel):  # noqa: F811
    t = board(panel)["total"]  # 18 planned, 13 done, 11 of them on time
    assert (t["not_done_pct"], t["not_on_time_pct"]) == (-27.78, -15.38)


def test_the_two_percentages_without_jobs():
    assert ds.two_scores(0, 0, 0) == (None, None) and ds.two_scores(3, 0, 0) == (-100.0, None) and ds.two_scores(2, 2, 2) == (0.0, 0.0)


# ---- the accuracy check says what this tab is ----------------------------------------------------

def test_the_accuracy_check_tells_a_score_tab_of_a_system_from_a_doer_s(scored):
    r = scored.post("/api/fms/check", json={"sheet_id": "SA", "source": "shared", "tab": "Data Feeder", "doer": "Asha"}, headers=H(ADMIN))
    assert r.status_code == 400
    assert r.json()["detail"] == ("This is a system's own score tab, not a doer's. BSM AI compares it by itself: open the system on the Dashboard "
                                  "and look at \"Checked against its own score\".")


def test_a_doer_s_tab_with_the_same_heading_is_still_checked(scored):
    scored.tabs["Task Count"] = [["From", "2026-12-01", "To", "2026-12-23"], ["System", "Current week planned", "Actual", "Late", "On time", "Pending", "Scoring"],
                                 ["Order FMS", 1, 1, 0, 1, 0, 0]]
    r = scored.post("/api/fms/check", json={"sheet_id": "SA", "source": "shared", "tab": "Task Count", "doer": "Asha"}, headers=H(ADMIN))
    assert r.status_code == 200 and [x["name"] for x in r.json()["rows"]] == ["Order FMS"]
