"""A week's score is saved once after the week ends and then never changes (sample grids, needs Postgres)."""
import asyncio
import copy
import json
from datetime import date, datetime

import pytest
from test_fms_layout import LAYOUT_A

from app import db, departments as dp, fms_layout, fms_lock, fms_report, store

pytestmark = pytest.mark.db

WEEK = date(2026, 11, 30)  # Mon 30 Nov - Sun 6 Dec: 4 jobs planned, score -62.5
MONDAY = date(2026, 12, 7)


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def fms(monkeypatch):
    """One department with one sheet; fms.now sets the clock, fms.grid is the sheet."""
    store.init()
    dp.init()
    for t in ("dept_systems", "departments", "dept_locked_scores", "dept_reports"):
        db.execute(f"DELETE FROM {t}")
    for t in ("dept_stage_jobs", "dept_weekly_scores"):
        db.execute(f"DELETE FROM warehouse.{t}")

    class Box:
        now = datetime(2026, 12, 7, 11, 0)
        grid = copy.deepcopy(LAYOUT_A)
        fail = False

    async def reader(system):
        if Box.fail:
            raise ValueError("Sheet is closed")
        return [list(r) for r in Box.grid]

    async def no_tabs(system):
        return []

    monkeypatch.setattr(dp, "READER", reader)
    monkeypatch.setattr(dp, "TABS", no_tabs)
    monkeypatch.setattr(dp, "_now", lambda: Box.now)
    monkeypatch.setattr(dp, "_today", lambda: Box.now.date())
    Box.dept = dp.add_department("Production")
    Box.system = dp.add_system(Box.dept["id"], name="Order FMS", kind="fms", source="shared", spreadsheet_id="SA", tab="",
                               layout=fms_layout.detect(LAYOUT_A), added_by="boss@bhaskarsilkmills.in")
    return Box


def test_due_week():
    assert fms_lock.due_week(datetime(2026, 12, 7, 9, 59), 0) is None  # Monday before 10: entries may still come in
    assert fms_lock.due_week(datetime(2026, 12, 7, 10, 0), 0) == WEEK
    assert fms_lock.due_week(datetime(2026, 12, 8, 23, 0), 0) == WEEK
    assert fms_lock.due_week(datetime(2026, 12, 9, 0, 0), 0) is None  # by now it is not the score at week close
    assert fms_lock.due_week(datetime(2026, 12, 13, 11, 0), 6) == date(2026, 12, 6)  # week starting on Sunday


def test_locked_score_stays_when_the_sheet_changes(fms):
    run(dp.refresh_all())
    card = dp.overview()["departments"][0]
    assert card["score"]["score_pct"] == -62.5
    assert card["locked"]["score_pct"] == -62.5 and card["locked"]["unread"] == 0
    fms.now = datetime(2026, 12, 9, 12, 0)
    fms.grid[6][10] = "08/12/2026"  # S2 of the first row is done after the week: for that week it stays not done
    run(dp.refresh_all())
    assert dp.overview()["departments"][0]["score"]["score_pct"] == -62.5
    fms.grid[6][10] = "06/12/2026"  # done on its last day, two days late, but typed in after the lock
    run(dp.refresh_all())
    card = dp.overview()["departments"][0]
    assert card["score"]["score_pct"] == -50.0
    assert card["locked"]["score_pct"] == -62.5
    d = dp.department_detail(fms.dept["id"])
    assert (d["locked"]["score_pct"], d["score"]["score_pct"]) == (-62.5, -50.0)
    assert d["systems"][0]["locked"]["score_pct"] == -62.5
    store_team = next(x for x in d["doers"] if x["doer"] == "Store Team")
    assert (store_team["locked"]["score_pct"], store_team["score_pct"]) == (-100.0, -50.0)


def test_rows_removed_from_the_sheet_keep_their_locked_week(fms):
    run(dp.refresh_all())
    fms.now = datetime(2026, 12, 9, 12, 0)
    del fms.grid[6:]
    fms.grid.append(["08/12/2026", "Party D", "L9", "", "09/12/2026", ""])
    run(dp.refresh_all())
    d = dp.department_detail(fms.dept["id"])
    assert d["score"]["score_pct"] is None and d["locked"]["score_pct"] == -62.5


def test_nothing_is_locked_before_ten_or_for_older_weeks(fms):
    fms.now = datetime(2026, 12, 7, 9, 0)
    run(dp.refresh_all())
    assert dp.overview()["departments"][0]["locked"] is None
    fms.now = datetime(2026, 12, 14, 11, 0)  # the service was down for a week: that week is not made up later
    run(dp.refresh_all())
    assert dp.overview(week="2026-11-30")["departments"][0]["locked"] is None


def test_week_without_jobs_is_not_locked(fms):
    fms.now = datetime(2026, 12, 28, 11, 0)
    run(dp.refresh_all())
    assert db.rows("SELECT * FROM dept_locked_scores") == []


def test_lock_says_when_a_sheet_could_not_be_read(fms):
    run(dp.refresh_system(fms.system["id"]))  # read on Sunday, before the lock
    fms.fail = True
    run(dp.refresh_all())
    assert dp.overview()["departments"][0]["locked"]["unread"] == 1


def test_a_stopped_system_is_not_an_unread_sheet(fms):
    old = dp.add_system(fms.dept["id"], name="Old FMS", kind="fms", source="shared", spreadsheet_id="SO", tab="",
                        layout=fms_layout.detect(LAYOUT_A), added_by="boss@bhaskarsilkmills.in")
    db.execute("UPDATE dept_systems SET status='Hold', last_error='Sheet is closed' WHERE id=%s", (old["id"],))
    run(dp.refresh_all())
    assert dp.overview()["departments"][0]["locked"]["unread"] == 0


def test_an_old_second_total_row_does_not_stop_the_lock(fms):
    """An earlier version wrote the jobs without a doer as a second department total."""
    run(dp.refresh_system(fms.system["id"]))
    db.execute("INSERT INTO warehouse.dept_weekly_scores (week_start, department_id, department, system_id, system, doer, planned, "
               "done, done_on_time, late, pending, score_pct) VALUES (%s,%s,'Production','','','',1,0,0,0,1,-100)",
               (WEEK, fms.dept["id"]))
    fms.fail = True
    run(dp.refresh_all())
    assert dp.overview()["departments"][0]["locked"]["planned"] == 4


def test_a_sheet_connected_late_in_the_week_is_not_locked(fms):
    fms.now = datetime(2026, 12, 11, 12, 0)
    run(dp.refresh_all())
    card = dp.overview()["departments"][0]
    assert card["score"]["planned"] == 4 and card["locked"] is None


def test_a_doer_whose_rows_are_gone_keeps_a_line(fms):
    run(dp.refresh_all())
    del fms.grid[6:]
    fms.grid.append(["08/12/2026", "Party D", "L9", "", "09/12/2026", ""])
    run(dp.refresh_all())
    doers = {x["doer"]: x for x in dp.department_detail(fms.dept["id"])["doers"]}
    assert doers.keys() == {"CRM team", "Store Team"}
    assert doers["Store Team"]["locked"]["score_pct"] == -100.0
    assert doers["Store Team"]["planned"] == 0 and doers["Store Team"]["score_pct"] is None


def test_another_first_weekday_keeps_the_locked_weeks(fms, monkeypatch):
    run(dp.refresh_all())
    monkeypatch.setattr(dp, "get_settings", lambda: {**dp.DEFAULT_SETTINGS, "week_start": 6})
    run(dp.refresh_all())  # 29 Nov - 5 Dec would be due now: nearly the same days again
    assert {r["week_start"] for r in db.rows("SELECT week_start FROM dept_locked_scores")} == {WEEK}
    assert [r["week_start"] for r in db.rows("SELECT week_start FROM dept_reports")] == [WEEK]
    card = dp.overview()["departments"][0]
    assert card["locked"]["score_pct"] == -62.5 and card["locked"]["from"] == "2026-11-30"
    assert len(dp.department_detail(fms.dept["id"])["doers"]) == 2
    fms.now = datetime(2026, 12, 13, 11, 0)  # the next Sunday: its week is new
    fms.grid.append(["08/12/2026", "Party D", "L9", "", "09/12/2026", ""])
    run(dp.refresh_all())
    locked = dp.overview()["departments"][0]["locked"]
    assert locked["planned"] >= 1 and locked["from"] == ""
    report = fms_report.read()["report"]
    assert report["start"] == "2026-12-06" and report["departments"][0]["prev"]["score_pct"] == -62.5


def test_live_scores_go_back_eight_weeks(fms):
    run(dp.refresh_all())
    fms.now = datetime(2027, 1, 20, 12, 0)  # week 8 counted from this one
    assert dp.overview(week="2026-11-30")["live"] and dp.department_detail(fms.dept["id"], week="2026-11-30")["live"]
    fms.now = datetime(2027, 1, 25, 12, 0)
    assert not dp.overview(week="2026-11-30")["live"]
    assert not dp.department_detail(fms.dept["id"], week="2026-11-30")["live"]


def test_deleted_department_leaves_no_locked_rows(fms):
    run(dp.refresh_all())
    dp.delete_department(fms.dept["id"])
    assert db.rows("SELECT * FROM dept_locked_scores") == []


def test_ai_sql_cannot_read_the_locked_scores(fms):
    assert "dept_locked_scores" in db.APP_TABLES


def test_jobs_without_a_doer_do_not_replace_the_department_total(fms):
    layout = fms_layout.detect(LAYOUT_A)
    layout["stages"][1]["doer"] = ""
    db.execute("UPDATE dept_systems SET layout=%s WHERE id=%s", (json.dumps(layout), fms.system["id"]))
    run(dp.refresh_all())
    assert "" in {r["doer"] for r in db.rows("SELECT doer FROM warehouse.dept_stage_jobs")}
    card = dp.overview()["departments"][0]
    assert card["score"]["planned"] == 4 and card["locked"]["planned"] == 4
    assert all(x["doer"] for x in dp.department_detail(fms.dept["id"])["doers"])
