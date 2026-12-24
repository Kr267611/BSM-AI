"""Turning a plain-language intent (already shaped by the model) into exact cells. Sample data only."""
from app.sheet_plan import Cell, NeedsInput, build

HEADER = ["Name", "Score", "Status", "Total"]
VALUES = [["Asha", "75", "Active", ""], ["Bala", "45", "Active", ""],
          ["Chetan", "49", "Review", ""], ["Asha K", "90", "Active", ""]]
RAW = [["Asha", 75, "Active", ""], ["Bala", 45, "Active", ""], ["Chetan", 49, "Review", ""], ["Asha K", 90, "Active", ""]]


def run(changes, header=HEADER, values=VALUES, raw=RAW, formulas=None):
    return build("Sheet1", header, values, raw, formulas or [list(r) for r in values], 1, changes)


def test_match_one_row_value():
    cells, warnings = run([{"rows": {"match": {"name": " asha "}}, "set": {"score": "82"}}])
    assert cells == [Cell("Sheet1!B2", 2, "Asha", "Score", "75", "", "82")]


def test_match_two_rows_needs_input():
    vals = VALUES + [["Asha", "60", "Active", ""]]
    out = run([{"rows": {"match": {"Name": "Asha"}}, "set": {"Score": "82"}}], values=vals, raw=RAW + [["Asha", 60, "Active", ""]])
    assert isinstance(out, NeedsInput) and out.reason == "rows_ambiguous"
    assert out.options == ["Asha (row 2)", "Asha (row 6)"]


def test_match_none_offers_near():
    out = run([{"rows": {"match": {"Name": "ash"}}, "set": {"Score": "82"}}])
    assert out == NeedsInput("rows_none", ["Asha (row 2)", "Asha K (row 5)"])


def test_where_less_than():
    cells, _ = run([{"rows": {"where": "Score < 50"}, "set": {"Status": "Review"}}])
    assert [c.row for c in cells] == [3, 4]
    assert [c.cell for c in cells] == ["Sheet1!C3", "Sheet1!C4"]


def test_where_numeric_uses_raw_and_skips_text():
    vals = [["Asha", "82%", "Active", ""], ["Bala", "n/a", "Active", ""]]
    raw = [["Asha", 82, "Active", ""], ["Bala", "n/a", "Active", ""]]
    cells, warnings = run([{"rows": {"where": "Score > 80"}, "set": {"Status": "Top"}}], values=vals, raw=raw)
    assert [c.row for c in cells] == [2]
    assert any("1 row skipped" in w for w in warnings)


def test_formula_row_placeholder():
    cells, _ = run([{"rows": {"where": "Score >= 0"}, "set": {"Total": "=B{row}*0.4"}}])
    assert cells[0].after == "=B2*0.4" and cells[3].after == "=B5*0.4"


def test_formula_must_start_with_equals():
    out = run([{"rows": {"where": "Score >= 0"}, "set": {"Total": "B{row}*2"}}])
    assert isinstance(out, NeedsInput) and out.reason == "bad_formula"


def test_unknown_column_lists_headings():
    out = run([{"rows": {"match": {"Name": "Asha"}}, "set": {"Marks": "1"}}])
    assert out == NeedsInput("column", ["Name", "Score", "Status", "Total"])


def test_duplicate_heading_needs_input():
    out = run([{"rows": {"match": {"Name": "Asha"}}, "set": {"Score": "1"}}], header=["Name", "Score", "Score", "Total"])
    assert isinstance(out, NeedsInput) and out.reason == "duplicate_heading"


def test_new_row_targets_first_empty_row():
    cells, _ = run([{"rows": {"new_row": True}, "set": {"Name": "Dev", "Score": "70"}}])
    assert [(c.cell, c.before_value, c.after) for c in cells] == [("Sheet1!A6", "", "Dev"), ("Sheet1!B6", "", "70")]


def test_over_50_rows_refused():
    vals = [[f"P{i}", "10", "Active", ""] for i in range(51)]
    raw = [[f"P{i}", 10, "Active", ""] for i in range(51)]
    out = run([{"rows": {"where": "Score < 50"}, "set": {"Status": "Review"}}], values=vals, raw=raw)
    assert isinstance(out, NeedsInput) and out.reason == "too_many"


def test_value_over_formula_warns():
    forms = [list(r) for r in VALUES]
    forms[0][3] = "=B2*2"
    cells, warnings = run([{"rows": {"match": {"Name": "Asha"}}, "set": {"Total": "5"}}], formulas=forms)
    assert cells[0].before_formula == "=B2*2"
    assert any("formula replaced by a value" in w for w in warnings)
    _, warnings = run([{"rows": {"match": {"Name": "Asha"}}, "set": {"Total": "=B2*3"}}], formulas=forms)
    assert any("will get another formula" in w for w in warnings)


def test_bad_where_needs_input():
    out = run([{"rows": {"where": "Score kuch bhi"}, "set": {"Status": "x"}}])
    assert isinstance(out, NeedsInput) and out.reason == "bad_change"


def test_column_beyond_z():
    header = [f"C{i}" for i in range(28)]
    vals = [["x"] * 28]
    cells, _ = build("T", header, vals, vals, vals, 1, [{"rows": {"match": {"C0": "x"}}, "set": {"C27": "y"}}])
    assert cells[0].cell == "T!AB2"
