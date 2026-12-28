"""The sheet's own score ("Data Feeder" tab) against BSM AI's counts for the same days. Made-up sheets and names only."""
from datetime import date

import pytest

from app import fms_match as fm

FIRST, LAST = date(2026, 12, 1), date(2026, 12, 23)
EPOCH = date(1899, 12, 30)
HEAD = ["", "Who", "What", "Benchmark", "Last Week Actual %", "Current Week Planned", "Current Week Actual", "Current Week Actual %", "Next Week Planned"]


def d(day, month=12):
    return date(2026, month, day)


def cell(x):
    return "" if x is None else (x - EPOCH).days


def feeder(jobs, *, counts=None, dates=("2026-12-01", "2026-12-23"), helper=None, score=None):
    """A score tab as the company makes it: days in C1/D1, counts in F4:H5, the jobs from row 9 in F:G and as days in J:K.
    jobs: (plan, actual); counts: (F4, G4, F5, G5), else what the jobs say; helper: how many rows J:K reaches."""
    inside = [(p, a) for p, a in jobs if FIRST <= p <= LAST]
    done = [(p, a) for p, a in inside if a and a <= LAST]
    f4, g4, f5, g5 = counts or (len(inside), len(done), len(done), sum(a <= p for p, a in done))
    h4 = score if score is not None else (g4 / f4 - 1) * 100 if f4 else 0
    rows = [["", "", *dates, "", ""], [], HEAD, ["", "", "Not done", "", "", f4, g4, h4], ["", "", "Not on time", "", "", f5, g5, ""], [], [],
            ["", "", "", "", "", "Planned", "Actual", "Time Delay", "", "Planned", "Actual", "Time Delay"]]
    for i, (p, a) in enumerate(jobs):
        rows.append(["", "", "", "", "", cell(p), cell(a), "", "", *([cell(p), cell(a)] if helper is None or i < helper else ["", ""])])
    return rows


def ours(jobs, stage="S1 Cutting", tab="FMS"):
    return [(tab, stage, p, a) for p, a in jobs]


STAGES = [("FMS", "S1 Cutting", 7, 8), ("FMS", "S2 Packing", 12, 13)]
BOTH = {"FMS": [(7, 8), (12, 13)]}
JOBS = [(d(2), d(2)), (d(5), d(7)), (d(9), None), (d(30, 11), d(30, 11)), (d(28), None)]  # 3 in the days: on time, late, open


def compare(jobs, values, company=BOTH, stages=STAGES):
    return fm.compare(fm.read(values), jobs, company, stages)


# ---- reading the tab ---------------------------------------------------------------------------

def test_the_days_and_counts_are_read_from_the_top():
    own = fm.read(feeder(JOBS))
    assert (own["start"], own["end"]) == (FIRST, LAST)
    assert (own["planned"], own["done"], own["on_time"]) == (3, 2, 1)


def test_dates_may_be_numbers_too():
    own = fm.read(feeder(JOBS, dates=(cell(FIRST), cell(LAST))))
    assert (own["start"], own["end"]) == (FIRST, LAST)


def test_a_tab_without_the_headings_is_not_a_score_tab():
    assert fm.read([["Week", "Plan"], [1, 2]]) is None and fm.read([]) is None


def test_the_other_kind_of_tab_has_on_time_and_late_below_each_other():
    own = fm.read(feeder(JOBS, counts=(3, 2, 1, 1)))  # F5 on time, G5 late: G4 is their sum
    assert (own["done"], own["on_time"]) == (2, 1)
    every = fm.read(feeder([(d(2), d(2)), (d(3), d(3))], counts=(2, 2, 2, 0)))  # all on time, none late
    assert every["on_time"] == 2


# ---- comparing ---------------------------------------------------------------------------------

def test_equal_counts_match():
    out = compare(ours(JOBS), feeder(JOBS))
    assert out["state"] == "same" and out["reasons"] == []
    assert out["sheet"] == {"planned": 3, "done": 2, "on_time": 1, "score_pct": -50.0} == out["ours"]
    assert (out["start"], out["end"]) == ("2026-12-01", "2026-12-23")


def test_a_job_done_after_the_last_day_is_not_done_yet_for_the_sheet_either():
    jobs = [(d(20), d(24)), (d(21), d(21))]
    out = compare(ours(jobs), feeder(jobs))
    assert out["state"] == "same" and out["until_end"] is True


def test_the_other_kind_counts_a_job_done_after_the_last_day():
    jobs = [(d(20), d(24)), (d(21), d(21)), (d(22), d(23))]
    out = compare(ours(jobs), feeder(jobs, counts=(3, 3, 1, 2)))
    assert out["state"] == "same" and out["ours"]["done"] == 3 and out["until_end"] is False


def test_helper_columns_that_stop_early():
    out = compare(ours(JOBS), feeder(JOBS, counts=(2, 2, 2, 1), helper=2))
    assert out["state"] == "differs" and out["explained"] is True
    assert out["reasons"] == ["Its columns J and K stop before the last rows, so 1 job of these days is not counted."]


def test_a_stage_the_formula_leaves_out():
    more = ours([(d(3), d(3)), (d(4), None)], "S2 Packing")
    out = compare(ours(JOBS) + more, feeder(JOBS), {"FMS": [(7, 8)]})
    assert out["explained"] is True and out["ours"]["planned"] == 5
    assert out["reasons"] == ["Its formula leaves out the stage S2 Packing (2 jobs)."]


def test_stages_left_out_without_a_job_in_these_days_are_no_reason():
    assert compare(ours(JOBS), feeder(JOBS), {"FMS": [(7, 8)]})["reasons"] == []


def test_a_tab_the_formula_leaves_out_and_one_only_the_sheet_counts():
    stages = [*STAGES, ("Coal", "S1 Buy", 3, 4)]
    out = compare(ours(JOBS) + ours([(d(3), None)], "S1 Buy", "Coal"), feeder(JOBS), {**BOTH, "Old": [(1, 2)]}, stages)
    assert out["reasons"] == ["Its formula leaves out the stage S1 Buy of the tab Coal (1 job).", "It also counts the tab Old, which BSM AI does not."]
    assert out["explained"] is False


def test_columns_that_are_one_off():
    out = compare(ours(JOBS), feeder(JOBS[:2]), {"FMS": [(8, 9), (12, 13)]})
    assert out["explained"] is False
    assert out["reasons"] == ["For the stage S1 Cutting it takes the columns I and J, BSM AI takes H and I."]


def test_broken_days_at_the_top():
    out = compare(ours(JOBS), feeder(JOBS, dates=("2026-12-23", "1899-12-30"), counts=(0, 0, 0, 0)))
    assert out["state"] == "differs" and out["sheet"] is None and out["ours"] is None
    assert out["reasons"] == ["The days at its top are wrong, so it counts nothing."]
    assert compare(ours(JOBS), feeder(JOBS, dates=("#REF!", "")))["reasons"] == out["reasons"]


def test_an_on_time_cell_that_counts_the_late_jobs():
    jobs = [(d(2), d(2)), (d(3), d(3)), (d(5), d(7))]
    out = compare(ours(jobs), feeder(jobs, counts=(3, 3, 3, 1)))
    assert out["state"] == "differs" and out["reasons"] == ["Its cell for on time (G5) counts the late jobs: 1 instead of 2."]
    assert out["explained"] is True


def test_a_cell_that_does_not_say_what_its_own_rows_say():
    jobs = [(d(2), d(2)), (d(3), d(3)), (d(5), d(7))]
    assert compare(ours(jobs), feeder(jobs, counts=(3, 3, 3, 0)))["reasons"] == ["Its cell for on time (G5) says 0, but its own rows have 2."]
    assert compare(ours(jobs), feeder(jobs, counts=(9, 3, 3, 2)))["reasons"] == ["Its cell for planned (F4) says 9, but its own rows have 3."]


def test_what_cannot_be_explained_is_said():
    out = compare(ours(JOBS[:2]), feeder(JOBS))
    assert out["explained"] is False and out["reasons"] == ["BSM AI did not find out why. Compare the jobs of these days by hand."]


def test_without_its_formulas_only_the_counts_are_compared():
    assert compare(ours(JOBS), feeder(JOBS), {})["state"] == "same"
    assert compare(ours(JOBS[:2]), feeder(JOBS), {})["state"] == "differs"


def test_many_left_out_stages_are_one_line():
    stages = [("FMS", f"S{n} Step", 7 + 5 * n, 8 + 5 * n) for n in range(9)]
    jobs = [("FMS", f"S{n} Step", d(2), None) for n in range(9)]
    out = compare(jobs, feeder([(d(2), None)]), {"FMS": [(7, 8)]}, stages)
    assert out["reasons"] == ["Its formula leaves out 8 stages: S1 Step, S2 Step, S3 Step, S4 Step, S5 Step and 3 more (8 jobs)."]


@pytest.mark.parametrize("bad", ["#REF!", "", "n/a"])
def test_a_count_that_is_no_number(bad):
    out = compare(ours(JOBS), feeder(JOBS, counts=(bad, 2, 2, 1), score=0))
    assert out["state"] == "differs" and out["sheet"] is None and out["reasons"] == ["Its counts (F4, G4 and G5) can't be read."]


def test_the_newest_tab_that_works_is_taken():
    bad, good = feeder(JOBS, dates=("2026-12-23", "")), feeder(JOBS)
    assert fm.best({"Data Feeder": bad, "Data Feeder1": good}) == "Data Feeder1"
    assert fm.best({"Data Feeder1": good, "Data Feeder": good}) == "Data Feeder"
    assert fm.best({"Data Feeder": bad}) == "Data Feeder" and fm.best({"Notes": [["x"]]}) == ""


def test_the_period_is_the_company_s():
    assert fm.month_to_date(d(28)) == (d(1), d(27))
    assert fm.month_to_date(d(1)) == (d(1, 11), d(30, 11))  # nothing of this month is over yet
    assert fm.month_to_date(d(2)) == (d(1), d(1))


def test_a_score_cell_that_does_not_follow_from_its_counts():
    out = compare(ours(JOBS), feeder(JOBS, score=6.67))
    assert out["state"] == "differs" and out["explained"] is True
    assert out["reasons"] == ["Its score cell (H4) says 6.67, but its own counts give -33.33."]
    assert compare(ours(JOBS), feeder(JOBS, score=-50.0))["state"] == "same"  # some tabs have the company's one score there


def test_more_than_one_cause_is_all_said():
    more = ours([(d(3), d(3))], "S2 Packing")
    out = compare(ours(JOBS) + more, feeder(JOBS, counts=(2, 2, 2, 1), helper=2), {"FMS": [(7, 8)]})
    assert len(out["reasons"]) == 2 and out["explained"] is True
    less = compare(ours(JOBS) + ours([(d(4), None)]), feeder(JOBS, counts=(2, 2, 2, 1), helper=2))
    assert less["reasons"][-1] == "That does not explain all of it." and less["explained"] is False


def test_only_the_days_in_the_first_row_with_dates_count():
    rows = feeder(JOBS, dates=("2026-12-23", "1899-12-30"))
    rows[1] = ["", "", "2026-12-14", "2026-12-21"]  # last week's days, below
    assert fm.read(rows)["start"] is None


def test_an_actual_that_is_no_date_counts_as_done_only_in_the_sheet():
    values = feeder(JOBS, counts=(3, 3, 3, 2))
    values[10][6] = values[10][10] = 7.0  # the open job of 9 December: somebody typed 7
    out = compare(ours(JOBS), values)
    assert out["reasons"] == ["It takes 1 job as done whose Actual is not a date."] and out["explained"] is True


def test_a_very_long_stage_name_is_cut():
    name = "STEP 04 - Follow up with the person who has it and make the voucher once more"
    stages = [("FMS", "S1 Cutting", 7, 8), ("FMS", name, 12, 13)]
    out = compare(ours(JOBS) + ours([(d(3), None)], name), feeder(JOBS), {"FMS": [(7, 8)]}, stages)
    assert out["reasons"] == ["Its formula leaves out the stage STEP 04 - Follow up with the person who has it and… (1 job)."]
