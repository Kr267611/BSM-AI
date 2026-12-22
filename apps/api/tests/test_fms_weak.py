"""Weak spots: the weakest systems, stages and doers over a period (sample data only)."""
from datetime import date, timedelta

from app import fms_weak
from app.dept_score import StageJob

START, END = date(2026, 11, 16), date(2026, 12, 13)  # four weeks
TODAY = date(2026, 12, 17)
PLAN = date(2026, 12, 1)


def jobs(n, done=0, on_time=0, *, dept="D1", system="S1", doer="Ramesh", stage="S1 Cutting", plan=PLAN, row0=1):
    """n jobs; the first on_time done on the Plan day, the rest of done a day late, the others pending."""
    out = []
    for i in range(n):
        actual = plan if i < on_time else (plan + timedelta(days=1) if i < done else None)
        out.append((dept, StageJob(system=system, row_no=row0 + i, row_key=str(row0 + i), stage=stage, doer=doer,
                                   plan=plan, actual=actual)))
    return out


def run(items, **kw):
    return fms_weak.breakdown(items, START, END, TODAY, **kw)


def test_systems_lowest_score_first_with_counts():
    out = run(jobs(10, 10, 10, system="S1") + jobs(10, 5, 0, system="S2"))
    assert [s["system"] for s in out["systems"]] == ["S2", "S1"]
    s2 = out["systems"][0]
    assert (s2["department"], s2["planned"], s2["late"], s2["pending"], s2["score_pct"]) == ("D1", 10, 5, 5, -75.0)
    assert out["systems"][1]["score_pct"] == 0.0


def test_period_pools_jobs_and_leaves_out_other_dates():
    inside = jobs(4, 4, 4) + jobs(4, 0, 0, plan=START, row0=10)  # first day counts
    outside = jobs(6, 0, 0, plan=END + timedelta(days=1), row0=20) + jobs(6, 0, 0, plan=START - timedelta(days=1), row0=30)
    s = run(inside + outside)["systems"][0]
    assert (s["planned"], s["pending"], s["score_pct"]) == (8, 4, -50.0)


def test_late_now_counts_open_jobs_planned_before_today_whatever_the_period():
    old = jobs(3, 0, 0, plan=START - timedelta(days=30), row0=50)  # outside the period, still pending
    future = jobs(2, 0, 0, plan=TODAY + timedelta(days=1), row0=60)
    s = run(jobs(5, 5, 5) + jobs(2, 0, 0, row0=40) + old + future)["systems"][0]
    assert s["late_now"] == 5


def test_weakest_stage_needs_enough_jobs():
    items = (jobs(6, 6, 6, stage="S1 Cutting") + jobs(6, 0, 0, stage="S2 Packing", row0=10)
             + jobs(2, 0, 0, stage="S3 Dispatch", row0=20))
    w = run(items)["systems"][0]["weakest_stage"]
    assert (w["stage"], w["planned"], w["score_pct"]) == ("S2 Packing", 6, -100.0)
    assert run(jobs(4, 0, 0))["systems"][0]["weakest_stage"] is None


def test_doer_in_each_system_lowest_first_and_small_counts_left_out():
    items = (jobs(6, 6, 6, doer="Ramesh", system="S1") + jobs(6, 6, 0, doer="Suresh", system="S1", row0=10)
             + jobs(5, 0, 0, doer="Ramesh", system="S2", row0=20) + jobs(4, 0, 0, doer="Suresh", system="S2", row0=30))
    out = run(items)
    rows = [(r["doer"], r["system"], r["score_pct"]) for r in out["system_doers"]]
    assert rows == [("Ramesh", "S2", -100.0), ("Suresh", "S1", -50.0), ("Ramesh", "S1", 0.0)]
    assert out["few"] == 1  # Suresh in S2 had 4 jobs


def test_department_doers_pool_their_systems_and_list_each_one():
    items = (jobs(6, 6, 6, doer="Ramesh", system="S1") + jobs(4, 0, 0, doer=" ramesh ", system="S2", row0=10)
             + jobs(5, 5, 5, doer="Suresh", system="S1", row0=20) + jobs(5, 0, 0, doer="Ramesh", dept="D2", row0=30))
    out = run(items)
    d1 = [d for d in out["doers"] if d["department"] == "D1"]
    assert [(d["doer"], d["planned"], d["score_pct"]) for d in d1] == [("Ramesh", 10, -40.0), ("Suresh", 5, 0.0)]
    assert [(s["system"], s["planned"], s["score_pct"]) for s in d1[0]["systems"]] == [("S2", 4, -100.0), ("S1", 6, 0.0)]
    assert [(d["department"], d["doer"]) for d in out["doers"] if d["department"] == "D2"] == [("D2", "Ramesh")]


def test_jobs_without_a_doer_count_for_the_system_only():
    out = run(jobs(5, 0, 0, doer="") + jobs(5, 5, 5, doer="Ramesh", row0=10))
    assert out["systems"][0]["planned"] == 10
    assert [r["doer"] for r in out["system_doers"]] == ["Ramesh"]
    assert [d["doer"] for d in out["doers"]] == ["Ramesh"]
    assert out["few"] == 0


def test_min_jobs_can_be_changed_and_nothing_planned_gives_empty_lists():
    assert [r["doer"] for r in run(jobs(2, 0, 0), min_jobs=2)["system_doers"]] == ["Ramesh"]
    out = run(jobs(3, 0, 0, plan=TODAY + timedelta(days=5)))
    assert out == {"systems": [], "system_doers": [], "doers": [], "few": 0}
