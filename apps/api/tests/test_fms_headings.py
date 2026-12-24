"""The many ways the company's sheets write their stage headings (sample grids only, no real sheet)."""
from datetime import date

import pytest

from app import fms_layout as fl

PLAN, DONE = 46361, 46362  # 05/12/2026, 06/12/2026


def cols(grid, **kw):
    return [(s["name"], s["plan_col"], s["actual_col"]) for s in fl.detect(grid, **kw)["stages"]]


def names(grid, **kw):
    return [(s["name"], s["doer"]) for s in fl.detect(grid, **kw)["stages"]]


# ---- the stage inside the heading ---------------------------------------------------------

@pytest.mark.parametrize("p1,a1,p2,a2", [
    ("S1_Planned", "S1_Actual", "S2_Planned", "S2_Actual"),
    ("Planned_Time_S1", "Actual_Time_S1", "Planned_Time_S2", "Actual_Time_S2"),
    ("S1_Followup_Planned", "S1_Last_Connected", "S2_Followup_Planned", "S2_Last_Connected"),
])
def test_stage_number_in_the_heading(p1, a1, p2, a2):
    grid = [["What", "", "Call the party", "", "", "Visit the party"], ["Who", "", "Asha", "", "", "Ravi"],
            ["Date", "Party", p1, a1, "STATUS", p2, a2], [PLAN, "P1", PLAN, DONE, "Done", PLAN, ""]]
    assert cols(grid) == [("S1 - Call the party", 2, 3), ("S2 - Visit the party", 5, 6)]
    assert [s["doer"] for s in fl.detect(grid)["stages"]] == ["Asha", "Ravi"]


def test_stage_name_in_the_heading():
    grid = [["Lot", "GREY CHECK PLANNED", "GREY CHECK ACTUAL", "GREY CHECK STATUS", "Planned\nIf the lot is late, tell the master",
             "Actual\nIf the lot is late, tell the master", "Send bill Planned", "Actual"],
            ["L1", PLAN, DONE, "Yes", PLAN, "", PLAN, ""]]
    assert cols(grid) == [("Grey check", 1, 2), ("If the lot is late, tell the master", 4, 5), ("Send bill", 6, 7)]
    assert fl.detect(grid)["stages"][0]["status_col"] == 3


def test_plan_date_and_due_date_headings():
    follow = [["Party", "Doer", "Next Followup Date/ plan Date", "Actual Date", "Status", "Plan Set By"], ["P1", "Asha", PLAN, DONE, "ok", "PC"]]
    assert cols(follow, title="Follow Ups") == [("Follow Ups", 2, 3)]
    due = [["Which day", "PLANNED DUE DATE", "Actual", "Planned", "Actual"], [PLAN, PLAN, DONE, PLAN, ""]]
    assert [c[1:] for c in cols(due)] == [(1, 2), (3, 4)]


def test_completion_date_when_there_is_no_actual():
    assert [c[1:] for c in cols([["Lot", "Planned", "COMPLETE", "Status"], ["L1", PLAN, DONE, "Done"]])] == [(1, 2)]
    assert [c[1:] for c in cols([["Lot", "Plan Date to Start ", "Completion Date", "Status"], ["L1", PLAN, DONE, "Done"]])] == [(1, 2)]
    with pytest.raises(ValueError, match="Actual"):  # a Yes / No column says nothing about the day
        fl.detect([["Lot", "Planned", "Complete", "Status"], ["L1", PLAN, "Yes", "Done"]])


def test_headings_that_are_not_stages():
    """A target quantity, a week's count, who made the plan, or a plan date with no Actual of its own."""
    grid = [["Lot", "Planned", "Actual", "Plan program date by Master", "Plan delivery date by Master", "", "Planned", "Actual"],
            ["L1", PLAN, DONE, PLAN, PLAN, "", PLAN, ""]]
    assert [c[1:] for c in cols(grid)] == [(1, 2), (6, 7)] and "left_out" not in fl.detect(grid)
    for a, b in (("Current Week Planned", "Current Week Actual"), ("Production Plan Qty", "Production Actual Qty")):
        with pytest.raises(ValueError, match="No stage blocks found"):
            fl.detect([["Lot", a, b], ["L1", 140, 130]])
    with pytest.raises(ValueError, match="No stage blocks found"):  # numbers under a name that could be a stage
        fl.detect([["Lot", "Dyeing Plan", "Dyeing Actual"], ["L1", 140, 130], ["L2", 150, 120]])


def test_plain_headings_go_first():
    """A named heading never takes the Actual of a plain "Planned"."""
    grid = [["Lot", "Planned", "New plan date by party", "Actual"], ["L1", PLAN, PLAN, DONE]]
    assert [c[1:] for c in cols(grid)] == [(1, 3)]


def test_an_empty_plan_heading_is_read_and_named():
    """"S1_Planned" was deleted by mistake: the dates left of S1_Actual are the plan, and a person is told."""
    grid = [["What", "", "Check", "", "Call"], ["Lot", "Current status", "", "S1_Actual", "S2_Planned", "S2_Actual"],
            ["L1", "ok", PLAN, DONE, PLAN, ""]]
    lay = fl.detect(grid)
    assert [(s["name"], s["plan_col"]) for s in lay["stages"]] == [("S1 - Check", 2), ("S2 - Call", 4)]
    assert lay["no_heading"] == [{"cell": "C2", "stage": "S1 - Check"}]
    grid[1][2] = "S1_Planned"  # someone puts the heading back: nothing has moved
    assert fl.check(grid, lay)
    empty = [["Lot", "", "Actual"], ["L1", "ok", DONE]]
    with pytest.raises(ValueError, match="No stage blocks found"):
        fl.detect(empty)


def test_an_empty_actual_heading_is_read_and_named():
    grid = [["Lot", "Planned_Time_S1", "", "Status_S1", "Planned_Time_S2", "Actual_Time_S2"], ["L1", PLAN, DONE, "Done", PLAN, ""]]
    lay = fl.detect(grid)
    assert [(s["name"], s["plan_col"], s["actual_col"]) for s in lay["stages"]] == [("S1", 1, 2), ("S2", 4, 5)]
    assert lay["no_heading"] == [{"cell": "C1", "stage": "S1"}]
    grid[1][2] = "ok"  # not a date: the stage has no Actual
    assert [c[0] for c in cols(grid)] == ["S2"] and fl.detect(grid)["left_out"] == ["S1"]


def test_two_plan_columns_side_by_side_are_one_stage():
    grid = [["What", "", "", "Give bill", "", "Pay bill"], ["Date", "Planned", "Planned", "Actual", "Remarks", "Planned", "Actual"], [PLAN, PLAN, PLAN, DONE, "", PLAN, ""]]
    lay = fl.detect(grid)
    assert [s["plan_col"] for s in lay["stages"]] == [2, 5] and "left_out" not in lay


def test_dates_inside_a_stage_are_not_a_stage_of_their_own():
    """"Plan delivery date | Actual delivery date" between the stages of a sheet that names its stages above them."""
    grid = [["What", "Ask the master", "", "", "", "Find the lot"], ["Lot", "Planned", "Actual", "Plan delivery date", "Actual Delivery Date", "Planned", "Actual"],
            ["L1", PLAN, DONE, PLAN, "", PLAN, ""]]
    assert [c[1:] for c in cols(grid)] == [(1, 2), (5, 6)]


def test_a_person_column_does_not_replace_a_named_doer():
    grid = [["Who", "Asha", "", "", "Ravi"], ["Lot", "Planned", "Actual", "Responsible Person", "Planned", "Actual"], ["L1", PLAN, "", "Suresh", PLAN, ""]]
    assert [s["doer_col"] for s in fl.detect(grid)["stages"]] == [None, None]


def test_job_names_skip_dates_and_counts():
    grid = [["Lot Inv Date", "Party Frequency", "Lot No", "Marka", "Planned", "Actual"], [PLAN, 3, "L1", "ABC", PLAN, ""]]
    assert fl.detect(grid)["key_cols"] == [2, 3]
    assert fl.detect([["Timestamp", "Planned", "Actual"], [PLAN, PLAN, ""]])["key_cols"] == [0]
    assert fl.detect([["Timestamp", "क्या काम है?", "Planned", "Actual"], [PLAN, "x", PLAN, ""]])["key_cols"] == [1]


def test_the_row_with_the_most_stages_is_the_heading_row():
    grid = [["Planned", "Planned", "Planned"], ["Lot", "S1_Planned", "S1_Actual", "S2_Planned", "S2_Actual"], ["L1", PLAN, "", PLAN, ""]]
    assert fl.detect(grid)["header_row"] == 2


# ---- names and doers above the blocks -----------------------------------------------------

def test_label_words_inside_a_block_are_skipped():
    grid = [["What", "Give bill to gate", "", "What", "Give bill to lab"], ["Who", "Asha", "", "Who", "Gate"],
            ["Date", "Planned", "Actual", "Planned", "Actual"], [PLAN, PLAN, DONE, PLAN, ""]]
    assert names(grid) == [("Give bill to gate", "Asha"), ("Give bill to lab", "Gate")]


def test_step_number_in_the_next_cell():
    grid = [["", "Step ", 2, "", "STAGE", "3"], ["", "Check the lot", "", "", "Tell the party"], ["", "Asha", "", "", "Ravi"],
            ["", "Report / GP note", "", "", "Phone"], ["Lot", "Planned", "Actual", "Remark", "Planned", "Actual"], ["L1", PLAN, "", "", PLAN, ""]]
    assert names(grid) == [("STEP 2 - Check the lot", "Asha"), ("STAGE 3 - Tell the party", "Ravi")]


def test_column_numbers_above_the_headings_are_not_names():
    grid = [["", "Col1", "Col2", "Col3", "Col4"], ["What", "Call", "", "Visit"], ["", "col5", "col6", "col7", "col8"],
            ["Lot", "Planned", "Actual", "Planned", "Actual"], ["L1", PLAN, "", PLAN, ""]]
    assert names(grid) == [("Call", ""), ("Visit", "")]


def test_two_stages_with_one_name_stay_apart():
    grid = [["What", "Check", "", "Check", "", "Check"], ["Who", "Asha", "", "Ravi", "", "Ravi"],
            ["Lot", "Planned", "Actual", "Planned", "Actual", "Planned", "Actual"], ["L1", PLAN, "", PLAN, "", PLAN, ""]]
    assert [n for n, _ in names(grid)] == ["Check (Asha)", "Check (Ravi)", "Check (Ravi) 2"]


def test_a_role_above_the_block_that_has_its_own_column():
    """"Who: Accountable person" means the person in that row's Accountable Person column."""
    grid = [["What", "", "", "", "Call", "", "Visit", "", "Close"], ["Who", "", "", "", "Accountable person", "", "Master", "", "Asha"],
            ["Lot", "Party", "ACCOUNTABLE PERSON", "Master Name", "Planned", "Actual", "Planned", "Actual", "Planned", "Actual"],
            ["L1", "P1", "Ravi", "Suresh", PLAN, "", PLAN, "", PLAN, ""], ["L2", "P2", "", "", PLAN, "", "", "", "", ""]]
    lay = fl.detect(grid)
    assert [s["doer_col"] for s in lay["stages"]] == [2, 3, None]
    assert [j.doer for j in fl.extract(grid, lay, "X")[0]] == ["Ravi", "Suresh", "Asha", "Accountable person"]


def test_a_doer_column_before_every_plan():
    grid = [["Lot", "Accountable Person - Doer name", "Planned Time", "Actual Time", "Remarks", "Accountable Person", "Planned Time", "Actual Time"],
            ["L1", "Asha", PLAN, "", "", "Ravi", PLAN, ""]]
    lay = fl.detect(grid)
    assert [s["doer_col"] for s in lay["stages"]] == [1, 5]


def test_a_plan_heading_in_the_first_column_is_no_stage():
    grid = [["Who", "", "Asha"], ["When", "", "After selection"], ["Planned", "Name", "Planned", "Actual"], ["", "P1", PLAN, ""]]
    lay = fl.detect(grid)
    assert [(s["plan_col"], s["doer"]) for s in lay["stages"]] == [(2, "Asha")] and "left_out" not in lay


# ---- checklists: one row per task ---------------------------------------------------------

@pytest.mark.parametrize("first", ["Name", "DOER", "", "Ramesh"])
def test_checklist(first):
    grid = [[first, "Email", "Department", "Task ID", "Freq", "Task", "Planned", "Actual", "Status"],
            ["Asha", "asha@example.com", "Admin", 12, "D", "Check the gate", PLAN, DONE, "Done"],
            ["Ravi", "ravi@example.com", "Admin", 13, "W", "Check the meter", PLAN, "", ""]]
    lay = fl.detect(grid)
    assert [(s["name"], s["doer_col"]) for s in lay["stages"]] == [("Checklist", 0)] and lay["key_cols"] == [3, 5]
    jobs, _ = fl.extract(grid, lay, "X")
    assert [(j.doer, j.row_key) for j in jobs] == [("Asha", "12|Check the gate"), ("Ravi", "13|Check the meter")]


def test_checklist_with_short_and_missing_headings():
    grid = [["Doer", "Email", "Dept", "Id", "D", "Task", "", "Actual", "Done"], ["Asha", "a@example.com", "QC", 1, "D", "Send report", PLAN, DONE, "Done"]]
    lay = fl.detect(grid)
    assert [(s["name"], s["plan_col"], s["doer_col"]) for s in lay["stages"]] == [("Checklist", 6, 0)] and lay["key_cols"] == [3, 5]


def test_one_stage_without_a_name_is_called_like_its_tab():
    grid = [["Party", "Planned", "Actual"], ["P1", PLAN, ""]]
    assert names(grid, title="Help Tickets") == [("Help Tickets", "")] and names(grid) == [("Stage 1", "")]


# ---- words and broken cells ---------------------------------------------------------------

def test_words_are_not_broken_cells():
    """"Not Required" in a Plan or Actual cell is what people write, not a mistake; the company's own score skips it too."""
    grid = [["Lot", "Planned", "Actual"], ["L1", "Not Required", "NOT REQUIRED"], ["L2", PLAN, "Pending"], ["L3", PLAN, DONE], ["L4", "Yes", ""]]
    lay = fl.detect(grid)
    jobs, unparsed = fl.extract(grid, lay, "X")
    assert [j.row_no for j in jobs] == [3, 4] and unparsed == 0 and fl.unread(grid, lay) == []
    assert fl.words(grid, lay) == {"not required": 2, "pending": 1, "yes": 1}


@pytest.mark.parametrize("bad", ["#REF!", "#VALUE!", "21/101/2026", "12/004/2026", "113/08/2026", "0112/2026", 21736.5, -618489.0, 127024, "05/12/20226", "05/12/1026"])
def test_broken_cells_are_counted(bad):
    grid = [["Lot", "Planned", "Actual"], ["L1", PLAN, bad], ["L2", PLAN, DONE]]
    lay = fl.detect(grid)
    jobs, unparsed = fl.extract(grid, lay, "X")
    assert unparsed == 1 and jobs[0].actual is None
    assert fl.unread(grid, lay)[0]["cell"] == "C2"


def test_dates_far_from_our_time_are_typing_mistakes():
    assert fl.parse_date("05/12/2026") == date(2026, 12, 5)
    assert fl.parse_date("05/12/1926") is None and fl.parse_date("05/12/2126") is None and fl.parse_date(25000) is None


def test_days_added_to_an_empty_cell_are_an_empty_cell():
    """=G7+3 with nothing in G7 gives 3, which the sheet shows as 02/01/1900."""
    grid = [["Lot", "S1_Planned", "S1_Actual", "S2_Planned", "S2_Actual"], ["L1", PLAN, DONE, 3.0, ""], ["L2", PLAN, "", "02/01/1900", ""]]
    lay = fl.detect(grid)
    jobs, unparsed = fl.extract(grid, lay, "X")
    assert len(lay["stages"]) == 2 and len(jobs) == 2 and unparsed == 0


def test_a_number_in_the_stage_name_is_not_a_count():
    grid = [["Lot", "GENERATE NEW LOT NUMBER PLANNED", "GENERATE NEW LOT NUMBER ACTUAL"], ["L1", PLAN, DONE]]
    assert cols(grid)[0][1:] == (1, 2)


def test_a_broken_actual_without_a_plan_date_hurts_nobody():
    grid = [["Lot", "Planned", "Actual"], ["L1", "Not Required", "#REF!"], ["L2", "", "#REF!"], ["L3", PLAN, "#REF!"], ["L4", "#REF!", "#REF!"]]
    lay = fl.detect(grid)
    assert fl.extract(grid, lay, "X")[1] == 2 and [u["cell"] for u in fl.unread(grid, lay)] == ["C4"]
