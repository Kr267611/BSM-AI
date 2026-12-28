"""Every tab of a system's sheet: what it is for, what its columns hold, and the logic in its formulas. Made-up sheets only."""
import asyncio
import json
from datetime import date

import pytest
from test_fms_every_tab import ADMIN
from test_fms_master_sync import H

from app import access, db, departments as dp, fms_book, fms_chat, fms_layout, fms_shelf, store, tools
from app.access import Person
from app.errors import ToolInputError

DAY = 46357  # 1 December 2026 as Google counts days
WORK = [
    ["When", "", "1", "", "", "2", "", ""],
    ["", "", "S1 - Cut - Asha", "", "", "S2 - Pack - Ravi", "", ""],
    ["Lot", "Party", "Plan", "Actual", "Status", "Plan", "Actual", "Status"],
    *([f"L{i}", f"Party {i % 3}", DAY + i, DAY + i, "Done" if i % 4 else "Hold", DAY + i + 2, "", ""] for i in range(1, 61)),
]
PARTY = '=IFERROR(VLOOKUP(A{r},Master!A:C,2,0),"")'
NEXT = '=IF(E{r}="Done",WORKDAY.INTL(D{r},F$1,"0000001",Holidays!$A$2:$A),"")'


def work_formulas(r):
    return ["", PARTY.format(r=r), f"=A{r}+C$1", "", "", NEXT.format(r=r), "", ""]


MASTER = [["Lot", "Party", "Mill"], *([f"L{i}", f"Party {i % 3}", "Mill 1"] for i in range(1, 13))]
PEOPLE = [["Name", "Department", "Email Address", "Mobile"], ["Asha", "Cutting", "asha@example.com", "9800000001"], ["Ravi", "Packing", "ravi@example.com", ""]]
OTHER_SHEET = "sample-other-sheet-0000000001"
BOOK = {
    "How to use": [["How to use this sheet"], ["Fill the Actual date"]], "FMS": WORK, "Master": MASTER, "People": PEOPLE,
    "Holidays": [["Date", "Holiday"], [DAY + 24, "Christmas"]], "Machines": [["Machine", "Doer Name"], ["Jet 1", "Asha"]], "Off days": [[DAY]],
    "Report": [["Party", "Lots", "Late"], ["Party 1", 20, "#REF!"], ["Party 2", 20, 3]],
    "Rates": [["Item", "Rate"], ["Yarn", 210.5], ["Dye", 90]],
    "Form responses 1": [["Timestamp", "What went wrong"], [DAY + .5, "Machine stopped"]], "Copy of FMS": WORK, "Sheet9": [],
}
FORMULAS = {
    "FMS": {r: work_formulas(r) for r in range(4, 64)},
    "Report": {2: ["=UNIQUE(FMS!B4:B)", "=COUNTIF(FMS!B:B,A2)", "=SUMIFS(#REF!,FMS!B:B,A2)"], 3: ["", "=COUNTIF(FMS!B:B,A3)", '=COUNTIFS(FMS!B:B,A3,FMS!F:F,"<"&TODAY())']},
    "Rates": {1: [f'=IMPORTRANGE("https://docs.google.com/spreadsheets/d/{OTHER_SHEET}/edit","Rates!A:B")', ""]},
}


def rows_of(tab):
    return sorted(FORMULAS.get(tab, {}).items())


def pages(book=BOOK, counted=("FMS",)):
    heads = {t: fms_book.heading(v[:40]) for t, v in book.items()}
    out = []
    for t, v in book.items():
        p = fms_book.page(t, v, heads[t], fms_layout.detect(v, title=t) if t in counted else None)
        fms_book.explain(p, rows_of(t), heads, v[:40])
        out.append(p)
    return {p["tab"]: p for p in fms_book.bind(out)}


def column(page, name):
    return next(c for c in page["columns"] if c["name"] == name)


# ---- what each tab is ---------------------------------------------------------------------------------

def test_each_tab_is_told_by_what_stands_in_it():
    assert {t: p["is"] for t, p in pages().items()} == {
        "How to use": "How to use", "FMS": "FMS, 2 stages", "Master": "A list", "People": "A list of people", "Holidays": "Holidays", "Report": "A report",
        "Rates": "Rows from another Google Sheet", "Machines": "A list with doers", "Off days": "Notes", "Form responses 1": "Answers of a form", "Copy of FMS": "A copy or an old tab, by its name", "Sheet9": "Empty"}


def test_a_tab_with_stages_that_does_not_count_says_so():
    assert pages(counted=())["FMS"]["is"] == "Has stages, but does not count for the score"


def test_every_row_and_column_is_counted():
    p = pages()["FMS"]
    assert (p["rows"], p["header_row"]) == (60, 3)
    assert [c["name"] for c in p["columns"]][:4] == ["Lot", "Party", "S1 - Cut: Plan", "S1 - Cut: Actual"]
    assert column(p, "S1 - Cut: Status") == {"col": "E", "name": "S1 - Cut: Status", "holds": "words", "filled": 60, "values": ["Done (45)", "Hold (15)"], "how": "Typed in"}
    assert (column(p, "S1 - Cut: Actual")["holds"], column(p, "S2 - Pack: Actual")["filled"]) == ("dates", 0)


def test_rows_with_only_a_number_or_an_unticked_box_are_not_filled():
    p = pages({"Cheques": [["S.No", "Party", "Cleared"], [1, "Party A", True], [2, "", False], [3, "", ""]]})["Cheques"]
    assert p["rows"] == 1 and column(p, "Cleared")["holds"] == "yes or no"


def test_emails_and_numbers_are_not_kept_as_examples():
    text = json.dumps(pages()["People"])
    assert "example.com" not in text and "9800000001" not in text
    assert column(pages()["People"], "Email Address")["holds"] == "emails"


def test_a_tab_of_plain_text_keeps_its_lines():
    p = pages({"Notes": [["1) Send the photo of the old part"], [], ["2) Ask the fitter's name"]]})["Notes"]
    assert (p["is"], p["columns"], p["lines"]) == ("Notes", [], ["1) Send the photo of the old part", "2) Ask the fitter's name"])


def test_holidays_without_a_heading_are_still_holidays():
    p = pages({"Holidays": [[DAY + 24], [DAY + 30]]})["Holidays"]
    assert p["is"] == "Holidays" and [(c["name"], c["holds"], c["filled"]) for c in p["columns"]] == [("Column A", "dates", 2)]


def test_a_week_as_a_heading_is_told_as_a_date():
    p = pages({"By week": [["Doer", "Team", "Post", DAY, DAY + 7], ["Asha", "A", "Fitter", 3, 4], ["Ravi", "B", "Fitter", 1, 2]]})["By week"]
    assert [c["name"] for c in p["columns"]] == ["Doer", "Team", "Post", "1 Dec 2026", "8 Dec 2026"]


# ---- the logic --------------------------------------------------------------------------------------------

def test_a_formula_is_told_with_the_headings_instead_of_the_cells():
    p = pages()["FMS"]
    assert column(p, "S2 - Pack: Plan")["formula"] == \
        '=IF([S1 - Cut: Status]="Done",WORKDAY.INTL([S1 - Cut: Actual],[F1: 2],"0000001",[Holidays › Date]),"")'
    assert column(p, "S2 - Pack: Plan")["how"] == "A date worked out from S1 - Cut: Status, S1 - Cut: Actual and the tab Holidays"
    assert column(p, "Party")["formula"] == '=IFERROR(VLOOKUP([Lot],[Master › Lot to Mill],2,0),"")'
    assert column(p, "Party")["how"] == "Looked up in the tab Master by Lot"


@pytest.mark.parametrize("formula, told, how", [
    ("=C5", "=[Qty, 1 row up]", "Worked out from Qty"), ("=C6-B6", "=[Qty]-[Item]", "Worked out from Qty and Item"),
    ("=SUM(C$3:C$99)", "=SUM([Qty])", "Added up from Qty"), ("=TODAY()", "=TODAY()", "Today's date"),
    ("=IF(B6=\"\",\"\",TODAY()-B6)", '=IF([Item]="","",TODAY()-[Item])', "Worked out from Item, and changes every day"),
    ("='Bank Holiday list'!B4", "=[Bank Holiday list › B4]", "Worked out from the tab Bank Holiday list"),
    ('="C5 is a word"&LOG10(C6)', '="C5 is a word"&LOG10([Qty])', "Worked out from Qty"),
    (f'=IMPORTRANGE("{OTHER_SHEET}","\'Rate card\'!A:B")', '=IMPORTRANGE("another Google Sheet","\'Rate card\'!A:B")', "Comes from the tab Rate card of another Google Sheet"),
    ("=IMPORTRANGE(Setup!A1,\"Stock!A:C\")", '=IMPORTRANGE([Setup › A1],"Stock!A:C")', "Comes from another Google Sheet"),
    ("=LAMBDA(A,A+C6)(1)", "=LAMBDA(A,A+[Qty])(1)", "Worked out from Qty"), ("=Rates!A1:A3", "=[Rates › Item]", "Worked out from the tab Rates"),
])
def test_formulas_in_words(formula, told, how):
    heads = {"Stock": (2, ["No", "Item", "Qty"]), "Rates": (1, ["Item", "Rate"])}
    got = fms_book.told(formula, 6, "Stock", heads, [])
    assert (got["formula"], got["how"]) == (told, how)


def test_a_stage_with_a_long_name_is_told_by_its_number():
    names = ["Lot", "STAGE 1 - Take the grey stock from the software: Status", "STAGE 1 - Take the grey stock from the software: Actual", "S2 - Pack: Plan"]
    got = fms_book.told('=IF(B4="Done",C4+2,"")', 4, "FMS", {"FMS": (3, names)}, [])
    assert (got["formula"], got["how"]) == ('=IF([STAGE 1: Status]="Done",[STAGE 1: Actual]+2,"")', "Worked out from STAGE 1: Status and STAGE 1: Actual")


def test_the_newest_row_says_how_a_column_works_now():
    """Old rows are often pasted as plain values, or have an older formula."""
    v = [["Item", "Rate"], *([f"I{i}", i] for i in range(9))]
    heads = {"Stock": fms_book.heading(v)}
    p = fms_book.page("Stock", v, heads["Stock"], None)
    fms_book.explain(p, [(2, ["I0", "=1+1"]), (10, ["I8", "=LEN(A10)"])], heads, v)
    assert column(p, "Rate")["formula"] == "=LEN([Item])" and column(p, "Item")["how"] == "Typed in"


def test_a_total_row_is_not_how_a_column_works():
    v = [["Item", "Qty", "Rate", "Amount"], ["Yarn", 2, 5, 10], ["Dye", 1, 4, 4], ["Total", 3, "", 14]]
    heads = {"Stock": fms_book.heading(v)}
    p = fms_book.page("Stock", v, heads["Stock"], None)
    fms_book.explain(p, [(2, ["", "", "", "=B2*C2"]), (3, ["", "", "", "=B3*C3"]), (4, ["", "=SUM(B2:B3)", "", "=SUM(D$2:D3)"])], heads, v)
    assert column(p, "Amount")["formula"] == "=[Qty]*[Rate]" and column(p, "Qty")["how"] == "Typed in, with a total in the sheet"


def test_which_tab_feeds_which():
    p = pages()
    assert (p["FMS"]["from"], p["Master"]["used_by"], p["FMS"]["used_by"]) == (["Master", "Holidays"], ["FMS"], ["Report"])
    assert p["Rates"]["sheets"] == [OTHER_SHEET] and OTHER_SHEET not in json.dumps(p["Rates"]["columns"])
    assert column(p["Rates"], "Rate")["how"] == "Beside the formula in column A, which can fill it"


def test_broken_cells_are_counted():
    assert column(pages()["Report"], "Late")["errors"] == 1
    assert not any("errors" in c for c in pages()["FMS"]["columns"])


# ---- reading and keeping ------------------------------------------------------------------------------------

@pytest.fixture
def shelf(client, monkeypatch):
    """Order FMS (connected) and Rate List (Format Other, only linked) in Production; Spare FMS in Store."""
    monkeypatch.setenv("ADMIN_EMAILS", ADMIN)
    for t in ("dept_systems", "departments", "dept_books"):
        db.execute(f"DELETE FROM {t}")
    db.execute("DELETE FROM skills WHERE id LIKE 'sys-%%'")
    store.set_setting(dp.MASTER_KEY, {"added_by": ADMIN})
    state = {"books": {"sheet-order-01": BOOK, OTHER_SHEET: {"Rates": BOOK["Rates"]}, "sheet-spare-01": {"Stock": MASTER}}, "read": [], "error": None}

    def opened(s):
        if state["error"]:
            raise state["error"]
        if s["spreadsheet_id"] == OTHER_SHEET and s["source"] == "shared":
            raise ToolInputError("not in the shared folder")
        return state["books"][s["spreadsheet_id"]]

    async def tabs(s):
        return list(opened(s))

    async def reader(s):
        state["read"].append((s["spreadsheet_id"], s["tab"]))
        return [list(r) for r in opened(s)[s["tab"]]]

    async def cells(s, wanted):
        out = []
        for area in wanted:
            tab, _, where = area.rpartition("!")
            tab, (a, b) = tab.strip("'"), (int("".join(ch for ch in x if ch.isdigit())) for x in where.split(":"))
            f = FORMULAS.get(tab, {}) if s["spreadsheet_id"] != "sheet-spare-01" else {}
            grid = opened(s)[tab][a - 1:b]
            out.append(([list(r) for r in grid], [f.get(i, list(map(str, r))) for i, r in enumerate(grid, a)]))
        return out
    for name, fn in (("TABS", tabs), ("READER", reader), ("CELLS", cells)):
        monkeypatch.setattr(dp, name, fn)
    monkeypatch.setattr(dp, "_today", lambda: date(2026, 12, 10))
    monkeypatch.setattr(fms_shelf, "PAUSE", 0)
    prod, spare = dp.add_department("Production"), dp.add_department("Store")

    def add(dept, name, sheet, layout=None, links=()):
        s = dp.add_system(dept["id"], name=name, kind="fms" if layout else "link", source="shared", spreadsheet_id=sheet if layout else "", tab="FMS" if layout else "",
                          layout=layout, link="" if layout else f"https://docs.google.com/spreadsheets/d/{sheet}/edit", added_by=ADMIN)
        db.execute("UPDATE dept_systems SET spreadsheet_id=%s, links=%s, format=%s WHERE id=%s", (
            sheet if not links else "", json.dumps([{"label": "Link", "url": f"https://docs.google.com/spreadsheets/d/{x}/edit"} for x in links]), "FMS" if not links else "Other", s["id"]))
        state[name] = s["id"]
    add(prod, "Order FMS", "sheet-order-01", fms_layout.detect(WORK))
    add(prod, "Rate List", OTHER_SHEET, links=(OTHER_SHEET,))
    add(spare, "Spare FMS", "sheet-spare-01")
    state.update(prod=prod["id"], store=spare["id"], read=[])
    yield state


def as_person(dept, everything=False):
    return access.CURRENT.set(Person("ramesh@example.com", False, {"chat": "view", "fms": "view"}, ("*",) if everything else (dept,)))


def ask(**args):
    return asyncio.run(fms_shelf.fms_sheet_map(args))


@pytest.mark.db
def test_every_sheet_is_read_to_the_end_once_a_day(shelf, monkeypatch):
    assert asyncio.run(fms_shelf.read_due()) == 3 and asyncio.run(fms_shelf.read_due()) == 0
    assert [t for sheet, t in shelf["read"] if sheet == "sheet-order-01"] == list(BOOK)  # every row of every tab
    book = json.loads(db.rows("SELECT book FROM dept_books WHERE spreadsheet_id='sheet-order-01'")[0]["book"])
    assert [t["tab"] for t in book] == list(BOOK) and book[1]["is"] == "FMS, 2 stages" and book[1]["rows"] == 60
    now = fms_shelf.time.time()
    monkeypatch.setattr(fms_shelf.time, "time", lambda: now + 25 * 3600)
    assert asyncio.run(fms_shelf.read_due(limit=2)) == 2


@pytest.mark.db
def test_a_busy_google_stops_the_round_and_another_error_waits_a_day(shelf):
    shelf["error"] = ToolInputError("Google API error (429): Quota exceeded")
    assert asyncio.run(fms_shelf.read_due()) == 0 and db.rows("SELECT * FROM dept_books") == []
    shelf["error"] = ToolInputError("no access")
    assert asyncio.run(fms_shelf.read_due()) == 0
    assert all("no access" in r["error"] for r in db.rows("SELECT * FROM dept_books"))
    shelf["error"] = None
    assert asyncio.run(fms_shelf.read_due()) == 0  # later
    assert asyncio.run(fms_shelf.read(shelf["Order FMS"]))  # or now, by hand
    assert db.rows("SELECT error FROM dept_books WHERE spreadsheet_id='sheet-order-01'")[0]["error"] == ""


@pytest.mark.db
def test_the_book_of_a_removed_system_goes_too(shelf):
    asyncio.run(fms_shelf.read_due())
    dp.remove_system(shelf["Spare FMS"])
    asyncio.run(fms_shelf.read_due())
    assert {r["spreadsheet_id"] for r in db.rows("SELECT * FROM dept_books")} == {"sheet-order-01", OTHER_SHEET}


@pytest.mark.db
def test_the_chat_knows_every_tab_and_its_logic(shelf):
    token = as_person(shelf["prod"])
    try:
        got = ask(system="Order FMS")  # not read yet: read now
        fms = next(t for t in got["tabs"] if t["tab"] == "FMS")
        assert len(got["tabs"]) == len(BOOK) and fms["from"] == ["Master", "Holidays"] and "S2 - Pack: Plan" in fms["columns"]
        rates = next(t for t in got["tabs"] if t["tab"] == "Rates")
        assert rates["other_sheets"] == ["the sheet of Rate List"] and OTHER_SHEET not in json.dumps(got)
        one = ask(system="Order FMS", tab="fms")
        assert one["tab"] == "FMS" and next(c for c in one["columns"] if c["col"] == "B")["how"] == "Looked up in the tab Master by Lot"
        with pytest.raises(ToolInputError, match="no tab 'Nothing'"):
            ask(system="Order FMS", tab="Nothing")
        with pytest.raises(ToolInputError, match="Pick one system"):
            ask(system="Spare FMS")
    finally:
        access.CURRENT.reset(token)


@pytest.mark.db
def test_the_chat_finds_a_column_in_all_sheets_of_the_person(shelf):
    asyncio.run(fms_shelf.read_due())
    token = as_person(shelf["store"])
    try:
        assert {(f["system"], f["tab"]) for f in ask(find="party")["found"]} == {("Spare FMS", "Stock")}
    finally:
        access.CURRENT.reset(token)
    token = as_person(shelf["prod"])
    try:
        found = ask(find="holidays")["found"]
        assert ("FMS", "S2 - Pack: Plan") in {(f["tab"], f.get("name")) for f in found} and all(f["system"] == "Order FMS" for f in found)
        assert ask(find="zebra")["found"] == []
        with pytest.raises(ToolInputError, match="system or find"):
            ask()
    finally:
        access.CURRENT.reset(token)


@pytest.mark.db
def test_a_sheet_opened_with_the_admin_s_login_is_for_people_with_all_departments(shelf):
    asyncio.run(fms_shelf.read_due())
    token = as_person(shelf["prod"])
    try:
        with pytest.raises(ToolInputError, match="all departments"):
            ask(system="Rate List")
        assert not any(f["system"] == "Rate List" for f in ask(find="rate")["found"])
    finally:
        access.CURRENT.reset(token)
    token = as_person("", everything=True)
    try:
        got = ask(system="Rate List")
        assert [t["tab"] for t in got["tabs"]] == ["Rates"] and got["used_by_systems"] == ["Order FMS"]
    finally:
        access.CURRENT.reset(token)


@pytest.mark.db
def test_the_tool_and_the_bot_know_about_it(client):
    assert tools.module_for(tools.FMS_TOOLS["fms_sheet_map"]) == ("fms", access.VIEW) and not tools.FMS_TOOLS["fms_sheet_map"].needs_approval
    assert "fms_sheet_map" in store.FMS_INSTRUCTIONS
    store.execute("UPDATE bots SET instructions=%s WHERE id='fms'", (store.FMS_INSTRUCTIONS_2026_12_25,))
    store.init()
    assert store.get_bot("fms")["instructions"] == store.FMS_INSTRUCTIONS
    assert fms_chat._header is fms_book.table_header  # the chat and the book see the same headings


@pytest.mark.db
def test_the_panel_shows_the_book_and_reads_it_again(shelf, client):
    url = f"/api/fms/systems/{shelf['Order FMS']}/book"
    assert client.get(url, headers=H(ADMIN)).json() == {"sheets": [{"sheet": "", "at": None, "error": "", "tabs": [], "used_by_systems": []}]}
    got = client.post(url, headers=H(ADMIN)).json()["sheets"][0]
    assert [t["tab"] for t in got["tabs"]] == list(BOOK) and got["at"] and next(t for t in got["tabs"] if t["tab"] == "Rates")["other_sheets"] == ["the sheet of Rate List"]
    assert OTHER_SHEET not in json.dumps(got)
    assert client.get("/api/fms/systems/nothing/book", headers=H(ADMIN)).status_code == 404
