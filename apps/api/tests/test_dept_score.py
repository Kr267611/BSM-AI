"""Weekly MIS scoring for the Departments page (sample data only)."""
from datetime import date, timedelta

from app import dept_score as ds
from app.dept_score import StageJob

WEEK = date(2026, 12, 7)  # a Monday


def job(plan, actual=None, doer="Store Team", system="Store FMS", row=1, stage="S1"):
    return StageJob(system=system, row_no=row, row_key=str(row), stage=stage, doer=doer, plan=plan, actual=actual)


def many(n_planned, n_done, n_on_time, **kw):
    """n_planned jobs planned on Tuesday; the first n_on_time done that day, the rest of n_done done a day late."""
    plan = WEEK + timedelta(days=1)
    out = []
    for i in range(n_planned):
        actual = plan if i < n_on_time else (plan + timedelta(days=1) if i < n_done else None)
        out.append(job(plan, actual, row=i + 1, **kw))
    return out


def test_company_formula_matches_task_count_sheet():
    # Score = -(Pending + Late / 2) / Planned x 100, Late = done after Plan, Pending = not done
    s = ds.score(many(140, 130, 100), WEEK)
    assert (s["planned"], s["done"], s["done_on_time"], s["late"], s["pending"]) == (140, 130, 100, 30, 10)
    assert s["score_pct"] == -17.86
    assert ds.score(many(80, 73, 52), WEEK)["score_pct"] == -21.88
    assert ds.score(many(10, 5, 0), WEEK)["score_pct"] == -75.0  # QC row: 5 late, 5 pending
    assert ds.score(many(23, 0, 0), WEEK)["score_pct"] == -100.0
    assert ds.score(many(14, 14, 14), WEEK)["score_pct"] == 0.0


def test_zero_planned_gives_none():
    s = ds.score([], WEEK)
    assert s["planned"] == 0 and s["score_pct"] is None
    assert ds.score(many(5, 0, 0), WEEK)["score_pct"] == -100.0


def test_late_actual_counts_done_not_on_time():
    s = ds.score([job(WEEK, WEEK + timedelta(days=6))], WEEK)
    assert (s["planned"], s["done"], s["done_on_time"], s["score_pct"]) == (1, 1, 0, -50.0)


def test_work_done_after_the_last_day_is_not_done_for_those_days():
    """As the company's own score counts it: G4 = Actual filled and not after the To date."""
    sunday = WEEK + timedelta(days=6)
    late = [job(WEEK, sunday + timedelta(days=1)), job(sunday, date(2027, 12, 13))]  # the second: a year typed wrong
    s = ds.score(late, WEEK)
    assert (s["planned"], s["done"], s["late"], s["pending"], s["score_pct"]) == (2, 0, 0, 2, -100.0)
    assert ds.score_range(late, WEEK, sunday + timedelta(days=1))["late"] == 1  # one day longer: done late


def test_a_doers_own_scoring_sheet_counts_late_work_whenever_it_was_done():
    s = ds.score_range([job(WEEK, WEEK + timedelta(days=10)), job(WEEK)], WEEK, WEEK + timedelta(days=6), whenever=True)
    assert (s["planned"], s["done"], s["late"], s["pending"]) == (2, 1, 1, 1)


def test_week_window_excludes_next_monday():
    jobs = [job(WEEK), job(WEEK + timedelta(days=6)), job(WEEK + timedelta(days=7)), job(WEEK - timedelta(days=1))]
    assert ds.score(jobs, WEEK)["planned"] == 2


def test_week_start():
    assert ds.week_start(date(2026, 12, 10)) == WEEK  # Thursday -> Monday
    assert ds.week_start(WEEK) == WEEK
    assert ds.week_start(date(2026, 12, 10), first_weekday=6) == date(2026, 12, 6)  # Sunday start


def test_pooled_department_score():
    jobs = many(100, 90, 90, system="A") + many(10, 0, 0, system="B")
    by = ds.scores_by(jobs, WEEK, key=lambda j: j.system)
    assert by["A"]["score_pct"] == -10.0 and by["B"]["score_pct"] == -100.0
    assert ds.score(jobs, WEEK)["score_pct"] == -18.18  # pooled, not the -55.0 average


def test_grade_uses_score():
    assert ds.grade({"score_pct": -5.0}) == ("green", "Good")
    assert ds.grade({"score_pct": -20.0}) == ("yellow", "Watch")
    assert ds.grade({"score_pct": -40.0}) == ("red", "Poor")
    assert ds.grade({"score_pct": None}) == ("none", "—")
    assert ds.grade({"score_pct": -12.0}, yellow=-15, red=-30) == ("green", "Good")


def test_trend_threshold():
    prev = {"score_pct": -20.0}
    assert ds.trend({"score_pct": -15.0}, prev) == "up"
    assert ds.trend({"score_pct": -21.0}, prev) == "flat"
    assert ds.trend({"score_pct": -25.0}, prev) == "down"
    assert ds.trend({"score_pct": None}, prev) == "flat"


def test_late_now():
    today = date(2026, 12, 10)
    jobs = [job(date(2026, 12, 8)), job(date(2026, 12, 8), date(2026, 12, 9)), job(today), job(date(2026, 12, 12))]
    assert ds.late_now(jobs, today) == [jobs[0]]


def test_doer_spelling_merges():
    assert ds.normal_doer("  Store   Team ") == ds.normal_doer("store team") == "store team"
    jobs = [job(WEEK, doer="Store Team"), job(WEEK, doer="store  team "), job(WEEK, doer="Dispatch")]
    by = ds.scores_by(jobs, WEEK, key=lambda j: ds.normal_doer(j.doer))
    assert by["store team"]["planned"] == 2 and by["dispatch"]["planned"] == 1


def test_score_range_inclusive():
    start, end = date(2026, 12, 1), date(2026, 12, 15)
    jobs = [job(start, start, row=1), job(end, None, row=2), job(end + timedelta(days=1), None, row=3),
            job(start - timedelta(days=1), None, row=4)]
    s = ds.score_range(jobs, start, end)
    assert (s["planned"], s["done"], s["pending"]) == (2, 1, 1)
    plan = date(2026, 12, 8)
    big = [job(plan, plan if i < 100 else (plan + timedelta(days=1) if i < 130 else None), row=i) for i in range(140)]
    assert ds.score_range(big, start, end)["score_pct"] == -17.86


def test_week_score_is_seven_day_range():
    jobs = many(10, 6, 3)
    assert ds.score(jobs, WEEK) == ds.score_range(jobs, WEEK, WEEK + timedelta(days=6))
