"""What is wrong in an FMS sheet, found from its cells. Pure; made-up sheets and names."""
from datetime import date

from app import fms_faults, fms_layout

TODAY = date(2026, 12, 10)
TOP = [["", "", "S1 - Call - Asha", "", "", "S2 - Pack - Ravi", "", ""],
       ["Lot", "Party", "Planned", "Actual", "Status", "Planned", "Actual", "Status"]]


def faults(*rows, top=TOP):
    grid = [*[list(r) for r in top], *[list(r) for r in rows]]
    return fms_faults.find(grid, fms_layout.detect(grid), TODAY)


def test_a_clean_sheet_has_none():
    assert faults(["L1", "A", "01/12/2026", "02/12/2026", "Done", "03/12/2026", "", ""],
                  ["L2", "B", "Not Required", "", "", "", "", ""], ["L3", "", 3.0, "-", "", "", "", ""]) == []


def test_formula_errors_are_one_fault_per_column_with_their_cells():
    out = faults(*([f"L{i}", "A", "01/12/2026", "02/12/2026", "", "#REF!", "", ""] for i in range(12)))
    assert out == [{"fault": "formula error #REF!", "column": "F", "stage": "S2 - Pack", "heading": "Planned", "count": 12,
                    "cells": [{"cell": f"F{i}"} for i in range(3, 11)], "effect": "these jobs are not counted"}]


def test_a_mistyped_date_is_shown_with_the_other_date_of_its_row():
    out = faults(["L1", "A", "05/12/2026", "12/004/2026", "", "", "", ""], ["L2", "A", "0112/2026", "", "", "", "", ""],
                 ["L3", "A", "06/12/2026", "06/122026", "", "", "", ""])
    assert [(f["fault"], f["column"], f["count"]) for f in out] == [("not a date", "D", 2), ("not a date", "C", 1)]
    assert out[0]["cells"] == [{"cell": "D3", "text": "12/004/2026", "planned": "2026-12-05"},
                               {"cell": "D5", "text": "06/122026", "planned": "2026-12-06"}]
    assert out[0]["effect"] == "these jobs count as pending" and out[1]["effect"] == "these jobs are not counted"


def test_a_word_in_actual_leaves_the_job_pending():
    out = faults(["L1", "A", "01/12/2026", "Yes", "", "", "", ""], ["L2", "A", "01/12/2026", "yes ", "", "", "", ""],
                 ["L3", "A", "Not Required", "Not Required", "", "", "", ""])
    assert [(f["fault"], f["count"], f["effect"]) for f in out] == [("a word in place of a date: Yes", 2, "these jobs count as pending")]
    assert [c["cell"] for c in out[0]["cells"]] == ["D3", "D4"]


def test_dates_that_can_not_be_right():
    out = faults(["L1", "A", "01/12/2026", "02/12/2027", "", "", "", ""], ["L2", "A", "01/12/2026", "02/12/2025", "", "", "", ""],
                 ["L3", "A", "01/12/2026", "11/12/2026", "", "01/12/2036", "", ""])
    assert [(f["fault"], [c["cell"] for c in f["cells"]]) for f in out] == [
        ("an Actual date in the future", ["D3", "D5"]), ("an Actual date more than 300 days before its Plan", ["D4"]),
        ("a Plan date more than three years ahead", ["F5"])]


def test_an_empty_heading_and_a_stage_without_actual():
    top = [["", "S1 - Call - Asha", "", "S2 - Pack - Ravi", ""], ["Lot", "", "Actual", "Planned", "Remarks"]]
    out = faults(["L1", "01/12/2026", "", "", ""], top=top)
    assert [(f["fault"], f.get("cells", [{}])[0].get("cell"), f["stage"]) for f in out] == [
        ("the heading is empty", "B2", "S1 - Call"), ("the stage has no Actual column", None, "S2 - Pack")]


# ---- the company's own score against the stages ---------------------------------------------------------

GRID = [*TOP, ["L1", "A", "01/12/2026", "", "", "02/12/2026", "", ""]]
LAY = {"FMS": (fms_layout.detect(GRID), GRID)}


def test_the_score_that_counts_what_bsm_ai_counts_has_no_fault():
    assert fms_faults.score({"FMS": [(2, 3), (5, 6)]}, LAY, ["FMS"]) == [] == fms_faults.score({}, LAY, ["FMS"])


def test_a_score_formula_that_reads_the_wrong_columns():
    out = fms_faults.score({"FMS": [(2, 3), (6, 7)]}, LAY, ["FMS"])
    assert out == [{"fault": "the company's own score reads the wrong columns", "tab": "FMS", "stage": "S2 - Pack",
                    "reads": "G:H (Actual, Status)", "should_read": "F:G (Planned, Actual)"}]


def test_a_stage_or_tab_that_the_score_leaves_out():
    assert fms_faults.score({"FMS": [(2, 3)]}, LAY, ["FMS"]) == [
        {"fault": "the company's own score does not count this stage", "tab": "FMS", "stage": "S2 - Pack", "columns": "F:G"}]
    assert fms_faults.score({"Joining": [(2, 3)]}, LAY, ["FMS"]) == [
        {"fault": "the company's own score does not count this tab, BSM AI does", "tab": "FMS"},
        {"fault": "the company's own score counts this tab, BSM AI does not", "tab": "Joining"}]


def test_errors_in_the_score_tab():
    top = [["=today()"], ["FMS/Task", "Current Week Planned"], ["TOTAL SCORE", "#NAME?", "#NAME?"], ["", "#NAME?"]]
    assert fms_faults.score_errors("Data Feeder", top) == [
        {"fault": "the company's own score shows #NAME?", "tab": "Data Feeder", "count": 3, "cells": [{"cell": "B3"}, {"cell": "C3"}, {"cell": "B4"}]}]
