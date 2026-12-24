"""What the company's own score formulas count (sample formulas only, no real sheet)."""
from app import fms_feeder as ff

TABS = ["Data Feeder", "FMS", "Coal", "Colour Stock", "Joining", "Master"]


def test_query_with_column_letters():
    f = '=ARRAYFORMULA({ QUERY(FMS!A8:BF900,"SELECT H,I,K WHERE NOT(H IS NULL)"); QUERY(FMS!A8:BF900, "select AB, AC where AB is not null",0) })'
    assert ff.counted([["", f]], TABS) == {"FMS": [(7, 8), (27, 28)]}


def test_query_with_col_numbers_counts_from_the_ranges_first_column():
    f = ('={IFERROR(QUERY(Coal!F7:G900,"SELECT Col1, Col2 WHERE NOT (Col1 IS NULL)",0),{"",""});'
         "IFERROR(QUERY('Colour Stock'!K7:M900,\"SELECT Col1, Col3 WHERE Col1 IS NOT NULL\",0),{\"\",\"\"})}")
    assert ff.counted([[f]], TABS) == {"Coal": [(5, 6)], "Colour Stock": [(10, 12)]}


def test_a_label_before_the_columns_is_not_a_column():
    f = """=QUERY(FMS!V16:W900, "SELECT '"&FMS!$V$3&"', Col1, Col2 WHERE NOT(Col1 IS NULL)", 0)"""
    assert ff.counted([[f]], TABS) == {"FMS": [(21, 22)]}


def test_single_columns_side_by_side():
    f = "=LET(stp, LAMBDA(p,a,s, p), VSTACK(stp(Joining!J7:J900, Joining!K7:K900, Joining!Z7:Z900), stp(Joining!N7:N900, Joining!O7:O900, Joining!P7:P900)))"
    assert ff.counted([[f]], TABS) == {"Joining": [(9, 10), (13, 14)]}


def test_only_tabs_of_this_sheet_and_never_the_score_tab_itself():
    rows = [["=QUERY('Data Feeder'!A8:K900,\"select J, K where J is not null\")", "=QUERY(Gone!A8:K900,\"select A, B where A is not null\")"],
            ["=QUERY(MASTER!A2:I900, \"SELECT G, H WHERE G IS NOT NULL\")", "text", 5, None]]
    assert ff.counted(rows, TABS) == {"Master": [(6, 7)]}


def test_no_formula_no_answer():
    assert ff.counted([["Week", 5, "=SUM(FMS!A1:A9)"]], TABS) == {}
    assert ff.counted([], TABS) == {}


def test_the_same_columns_twice_count_once():
    f = '=QUERY(FMS!A8:Z9,"SELECT H,I WHERE H IS NOT NULL")'
    assert ff.counted([[f, f]], TABS) == {"FMS": [(7, 8)]}
