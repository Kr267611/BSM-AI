"""Reading FMS stage blocks out of a sheet grid (sample grids only, no real sheet)."""
from datetime import date

import pytest

from app import fms_layout as fl

LAYOUT_A = [
    ["11/12/2026", "Sample Order FMS"],
    ["What", "Orders"],
    ["Who", "Owner"],
    ["How", "ERP"],
    ["", "", "", "", "S1 - CRR - CRM team", "", "", "", "", "S2 - Dispatch - Store Team"],
    ["Date", "Party", "Lot", "Final Status", "Plan", "Actual", "Status", "Next Stage", "Delay",
     "Plan", "Actual", "Status", "Next Stage", "Delay"],
    ["01/12/2026", "Party A", "L1", "S2 pending", "02/12/2026", "02/12/2026", "DONE", "S2", "0",
     "04/12/2026", "", "", "", ""],
    ["01/12/2026", "Party B", "L2", "CLOSED at S1", "02/12/2026", "03/12/2026", "PAYMENT ISSUE", "CLOSED", "1",
     "", "", "", "", ""],
    ["03/12/2026", "Party C", "L3", "S1 pending", 46361, "", "", "", "", "", "", "", "", ""],
]

LAYOUT_B = [
    ["Repeat Spare Part FMS"],
    ["", "", "STEP 1", "", "", "STEP 2"],
    ["What", "", "Raise indent", "", "", "Check stock"],
    ["Who", "", "Store Team", "", "", "Purchase Team"],
    ["How", "", "ERP", "", "", "Phone"],
    ["When", "", "1", "", "", "2"],
    ["Date", "Part", "Planned", "Actual", "Remarks", "Planned", "Actual", "Remarks"],
    ["01/12/2026", "Bearing", "2/12/2026", "2/12/2026 14:30", "ok", "4/12/2026", "", ""],
]


def stages(layout):
    return [{k: s[k] for k in ("name", "doer", "plan_col", "actual_col", "status_col")} for s in layout["stages"]]


def test_detect_layout_a():
    lay = fl.detect(LAYOUT_A)
    assert (lay["header_row"], lay["data_row"]) == (6, 7)
    assert stages(lay) == [
        {"name": "S1 - CRR", "doer": "CRM team", "plan_col": 4, "actual_col": 5, "status_col": 6},
        {"name": "S2 - Dispatch", "doer": "Store Team", "plan_col": 9, "actual_col": 10, "status_col": 11},
    ]
    assert lay["key_cols"] == [1, 2]
    assert all(s["doer_col"] is None for s in lay["stages"])


def test_detect_layout_b():
    lay = fl.detect(LAYOUT_B)
    assert (lay["header_row"], lay["data_row"]) == (7, 8)
    assert stages(lay) == [
        {"name": "STEP 1 - Raise indent", "doer": "Store Team", "plan_col": 2, "actual_col": 3, "status_col": 4},
        {"name": "STEP 2 - Check stock", "doer": "Purchase Team", "plan_col": 5, "actual_col": 6, "status_col": 7},
    ]


def test_detect_key_value_labels():
    grid = [["", "STEP 1 - What: Pack bales", ""], ["", "Who - Packing Team", ""],
            ["Lot", "Plan Date", "Actual Date"], ["L9", "05/12/2026", ""]]
    lay = fl.detect(grid)
    assert stages(lay) == [{"name": "STEP 1 - Pack bales", "doer": "Packing Team", "plan_col": 1, "actual_col": 2,
                            "status_col": None}]


def test_no_blocks_raises():
    with pytest.raises(ValueError, match="No stage blocks found"):
        fl.detect([["Lot", "Party", "Meter"], ["L1", "Party A", "100"]])


def test_plan_without_actual_raises():
    with pytest.raises(ValueError, match="Actual"):
        fl.detect([["Lot", "Plan", "Status"], ["L1", "02/12/2026", "DONE"]])


def test_extract_skips_blank_plan():
    jobs, unparsed = fl.extract(LAYOUT_A, fl.detect(LAYOUT_A), "Order FMS")
    assert unparsed == 0
    assert [(j.row_no, j.stage, j.plan, j.actual) for j in jobs] == [
        (7, "S1 - CRR", date(2026, 12, 2), date(2026, 12, 2)),
        (7, "S2 - Dispatch", date(2026, 12, 4), None),
        (8, "S1 - CRR", date(2026, 12, 2), date(2026, 12, 3)),
        (9, "S1 - CRR", date(2026, 12, 5), None),
    ]  # row 8 closed at S1: no S2 job
    assert jobs[0].row_key == "Party A|L1" and jobs[0].doer == "CRM team" and jobs[0].system == "Order FMS"


def test_extract_layout_b_times():
    jobs, _ = fl.extract(LAYOUT_B, fl.detect(LAYOUT_B), "Spare FMS")
    assert [(j.stage, j.plan, j.actual, j.doer) for j in jobs] == [
        ("STEP 1 - Raise indent", date(2026, 12, 2), date(2026, 12, 2), "Store Team"),
        ("STEP 2 - Check stock", date(2026, 12, 4), None, "Purchase Team"),
    ]


def test_extract_doer_column():
    lay = fl.detect(LAYOUT_A)
    lay["stages"][0]["doer_col"] = 1
    jobs, _ = fl.extract(LAYOUT_A, lay, "Order FMS")
    assert [j.doer for j in jobs if j.stage == "S1 - CRR"] == ["Party A", "Party B", "Party C"]
    assert [j.doer for j in jobs if j.stage == "S2 - Dispatch"] == ["Store Team"]


@pytest.mark.parametrize("value", [46361, 46361.6, "46361", "05/12/2026", "5/12/26", "05-12-2026", "05.12.2026",
                                   "05/12/2026 14:30", "5 Dec 2026", "05-Dec-2026", "December 5, 2026", "2026-12-05"])
def test_parse_date_forms(value):
    assert fl.parse_date(value) == date(2026, 12, 5)


@pytest.mark.parametrize("value", ["", "-", "  ", None, "soon", "31/02/2026", "5", True])
def test_parse_date_rejects(value):
    assert fl.parse_date(value) is None


def test_unparsed_count():
    grid = [list(r) for r in LAYOUT_A]
    grid[6][4] = "35/12/2026"
    grid[7][5] = "#REF!"
    jobs, unparsed = fl.extract(grid, fl.detect(LAYOUT_A), "Order FMS")
    assert unparsed == 2
    assert all(j.row_no != 7 or j.stage != "S1 - CRR" for j in jobs)
    assert next(j for j in jobs if j.row_no == 8 and j.stage == "S1 - CRR").actual is None


def test_check_detects_inserted_column():
    lay = fl.detect(LAYOUT_A)
    assert fl.check(LAYOUT_A, lay)
    shifted = [r[:3] + [""] + r[3:] for r in LAYOUT_A]
    assert not fl.check(shifted, lay)
    assert fl.check([[str(c).upper() + " " for c in r] for r in LAYOUT_A], lay)  # case and spaces don't matter


def test_detect_playbook_en_dash_labels():
    """The playbook writes stage labels with an en dash: "S3 – CRR – CRM team"."""
    grid = [list(r) for r in LAYOUT_A]
    grid[4] = ["", "", "", "", "S1 – CRR – CRM team", "", "", "", "", "S2 — Dispatch — Store Team"]
    assert stages(fl.detect(grid))[:2] == [
        {"name": "S1 - CRR", "doer": "CRM team", "plan_col": 4, "actual_col": 5, "status_col": 6},
        {"name": "S2 - Dispatch", "doer": "Store Team", "plan_col": 9, "actual_col": 10, "status_col": 11},
    ]


def test_detect_doer_column_before_blocks():
    """A sheet with one "Doer" column (one row per task) gets it as every stage's doer column."""
    grid = [["Order No", "Step", "Doer", "HOD", "Planned", "Actual", "Remarks"],
            ["O1", "Weaving", "Sample Doer", "Sample HOD", "02/12/2026", "", ""]]
    lay = fl.detect(grid)
    assert [s["doer_col"] for s in lay["stages"]] == [2]
    jobs, _ = fl.extract(grid, lay, "X")
    assert jobs[0].doer == "Sample Doer"


def test_detect_doer_column_inside_block():
    grid = [["Lot", "Plan", "Actual", "Doer Name", "Plan", "Actual"],
            ["L1", "02/12/2026", "", "Asha", "03/12/2026", ""]]
    lay = fl.detect(grid)
    assert [s["doer_col"] for s in lay["stages"]] == [3, None]


def test_health_counts_sheet_problems():
    grid = [list(r) for r in LAYOUT_A]
    grid[6] = grid[6][:7] + ["CHECK STATUS"] + grid[6][8:]
    grid.append(["03/12/2026", "Party C", "L3", "DUPLICATE", "", "", "", "", ""])
    h = fl.health(grid, fl.detect(LAYOUT_A))
    assert h == {"check_status": 1, "duplicate": 1, "rows": 4}


# ---- how dates are written ----------------------------------------------------------------

def month_first_grid():
    """The same dates as Indian staff would write 02/12, 13/12 and 25/12 December 2026, in a month-first sheet."""
    return [["Party", "Plan", "Actual"], ["A", "12/02/2026", "12/13/2026"], ["B", "12/13/2026 10:30:00", ""],
            ["C", "12/25/2026", "12/02/2026"]]


def test_month_first_dates_are_read_as_such():
    grid = month_first_grid()
    jobs, unparsed = fl.extract(grid, fl.detect(grid), "X")
    assert [(j.plan, j.actual) for j in jobs] == [
        (date(2026, 12, 2), date(2026, 12, 13)), (date(2026, 12, 13), None), (date(2026, 12, 25), date(2026, 12, 2))]
    assert unparsed == 0


def test_day_first_stays_the_rule():
    grid = [["Party", "Plan", "Actual"], ["A", "02/12/2026", ""], ["B", "25/12/2026", ""], ["C", "12/25/2026", ""]]
    jobs, unparsed = fl.extract(grid, fl.detect(grid), "X")  # both ways of writing: the odd one is not guessed at
    assert [j.plan for j in jobs] == [date(2026, 12, 2), date(2026, 12, 25)] and unparsed == 1
    assert not fl.month_first(["02/12/2026", "05/12/2026"])


def test_unread_cells_are_named_one_of_each_kind():
    grid = [["Party", "Plan", "Actual"], ["A", "02/12/2026", "#N/A"], ["B", "31/02/2026", "#N/A"], ["C", "24-Dec", "25-Dec"]]
    lay = fl.detect(grid)
    assert fl.unread(grid, lay) == [{"cell": "C2", "text": "#N/A"}, {"cell": "B3", "text": "31/02/2026"},
                                    {"cell": "B4", "text": "24-Dec"}]
    assert fl.unread(grid, lay, limit=1) == [{"cell": "C2", "text": "#N/A"}]


# ---- names above the blocks ---------------------------------------------------------------

def test_labels_with_other_row_names():
    grid = [["Stage", "", "Payment follow up", "", "", "Entry in ERP"], ["Who :", "", "Asha", "", "", "Ravi"],
            ["TAT", "", "2 days", "", "", "1 day"], ["Date", "Party", "Planned", "Actual", "Remarks", "Planned", "Actual"]]
    assert [(s["name"], s["doer"]) for s in fl.detect(grid)["stages"]] == [("Payment follow up", "Asha"), ("Entry in ERP", "Ravi")]


def test_a_plain_title_above_the_block_is_its_name():
    grid = [["Part payment", "", "", ""], ["", "", "Call the party", ""], ["", "", 46361, ""],
            ["Date", "Party", "Planned", "Actual"]]
    assert [(s["name"], s["doer"]) for s in fl.detect(grid)["stages"]] == [("Call the party", "")]
    grid[1][2] = "12"
    assert fl.detect(grid)["stages"][0]["name"] == "Stage 1"


def test_the_first_stage_is_named_from_the_start_of_its_block():
    """The first stage's title and doer often stand above the first column of the row (merged up to its Plan column)."""
    head = ["From", "Party", "Planned_Time_S1", "Actual_Time_S1", "Planned_Time_S2", "Actual_Time_S2", "Planned_Time_S3", "Actual_Time_S3"]
    grid = [["Stage 1", "", "", "", "Stage 2", "", "Stage 3", ""], ["Prepare the summary", "", "", "", "Check and sign", "", "Send to the bank", ""],
            ["Accounts Department", "", "", "", "Jay", "", "Chand", ""], ["5", "", "", "", "4", "", "2", ""], head]
    first = fl.detect(grid)["stages"][0]
    assert (first["name"], first["doer"]) == ("STAGE 1 - Prepare the summary", "Accounts Department")
    # its doer stands above the Plan column already, only the title at the start
    grid[0][0], grid[2][0], grid[2][2] = "x", "", "Accounts Department"
    first = fl.detect(grid)["stages"][0]
    assert (first["name"], first["doer"]) == ("S1 - Prepare the summary", "Accounts Department")


def test_a_sheet_s_own_title_does_not_name_its_first_stage():
    head = ["Date", "Party", "Planned", "Actual", "Planned", "Actual", "Planned", "Actual"]
    grid = [["Payment FMS", "", "", "", "Call", "", "Visit", ""], ["Who", "", "", "", "Jay", "", "Chand", ""], head]
    assert [(s["name"], s["doer"]) for s in fl.detect(grid)["stages"]][0] == ("Stage 1", "")
    grid = [["Payment FMS", "", "", "", "", "", "", ""], ["", "", "Call", "", "Visit", "", "Close", ""], ["", "", "Jay", "", "Chand", "", "Asha", ""], head]
    assert fl.detect(grid)["stages"][0]["name"] == "Call"
