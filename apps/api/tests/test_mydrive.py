"""The personal-Drive tools against the pretend Drive in evals/fake_drive.json."""
import pytest

from app import mydrive
from app.errors import ToolInputError


def top(r):
    return r["files"][0]["name"] if r["files"] else None


def test_search_forgives_typo_and_filler_words(fake_drive):
    r = mydrive.mydrive_search({"query": "find fms old grey to prograzm new"})
    assert top(r) == "FMS - Old Grey To Program New"
    assert r["searched_words"] == ["fms", "old", "grey", "prograzm", "new"]


def test_search_exact_name_is_100(fake_drive):
    r = mydrive.mydrive_search({"query": "Nigeria Sales V1 sheet dhoondh", "type": "sheet"})
    assert top(r) == "Nigeria Sales V1" and r["files"][0]["match"] == "100%" and r["note"] == ""


def test_search_typo_in_first_word(fake_drive):
    assert top(mydrive.mydrive_search({"query": "nigerai sales"})) == "Nigeria Sales V1"


def test_search_finds_by_content(fake_drive):
    names = [f["name"] for f in mydrive.mydrive_search({"query": "looms"})["files"]]
    assert "Monthly Report November" in names


def test_search_nothing_says_what_it_tried(fake_drive):
    r = mydrive.mydrive_search({"query": "purchase register 2026"})
    assert r["count"] == 0 and "purchase" in r["note"]


def test_read_finds_header_below_title(fake_drive):
    r = mydrive.mydrive_read({"file_id": "fakeNigeriaSales01"})
    assert r["tab"] == "Sales" and r["columns"] == ["Party", "City", "Invoice Date", "Amount"] and r["row_count"] == 10


def test_read_accepts_a_link(fake_drive):
    r = mydrive.mydrive_read({"file_id": "https://docs.google.com/spreadsheets/d/fakeNigeriaSales01/edit#gid=0", "tab": "notes"})
    assert r["tab"] == "Notes"


def test_read_doc_text(fake_drive):
    assert "Monthly report" in mydrive.mydrive_read({"file_id": "fakeMonthlyRpt01"})["text"]


def test_totals_are_exact(fake_drive):
    r = mydrive.mydrive_sheet_total({"file_id": "fakeNigeriaSales01", "sum_columns": ["amount"], "group_by": "Party"})
    g = {x["group"]: x for x in r["groups"]}
    assert r["grand_total"]["Amount"] == 1037000
    assert g["Lagos Textiles"]["Amount"] == 445000 and g["Lagos Textiles"]["rows"] == 3
    assert r["groups"][0]["group"] == "Lagos Textiles"  # biggest first


def test_totals_with_filter(fake_drive):
    r = mydrive.mydrive_sheet_total({"file_id": "fakeNigeriaSales01", "sum_columns": ["Amount"],
                                     "filter_column": "City", "filter_value": "abuja"})
    assert r["grand_total"]["Amount"] == 170500


def test_unknown_column_lists_real_ones(fake_drive):
    with pytest.raises(ToolInputError, match="Columns: Party, City, Invoice Date, Amount"):
        mydrive.mydrive_sheet_total({"file_id": "fakeNigeriaSales01", "sum_columns": ["Qty"]})


def test_missing_file(fake_drive):
    with pytest.raises(ToolInputError, match="access"):
        mydrive.mydrive_read({"file_id": "doesNotExist123"})
