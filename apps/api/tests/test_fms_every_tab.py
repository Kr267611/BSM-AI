"""Every tab of an FMS sheet: finding the stages without a tab name, and Ask FMS about any tab.

Made-up sheet: "How to use" comes first (as in many company sheets), the FMS tab has another name, "Cheques" has
amounts, "Chart data" is empty. Nothing here talks to Google."""
import asyncio
import json
from datetime import date

import pytest
from test_fms_layout import LAYOUT_A

from app import access, db, departments as dp, fms_chat, fms_layout, mydrive, store, tools
from app.access import Person
from app.errors import ToolInputError

pytestmark = pytest.mark.db

ADMIN, OTHER = "boss@bhaskarsilkmills.in", "deepak@bhaskarsilkmills.in"
HELP = [["How to use this sheet"], ["1", "Fill the Actual date"], ["2", "Never delete a row"]]
RULES = [["Stage", "Status", "Next Stage"], ["S1", "DONE", "S2"], ["S1", "PAYMENT ISSUE", "CLOSED"]]
CHEQUES = [
    ["Cheque register", "", "", ""],
    [],
    ["Date", "Party", "Amount", "Cleared"],
    ["01/12/2026", "Party A", "1,500.50", "TRUE"],
    ["02/12/2026", "Party B", "2,000", "FALSE"],
    [],
    ["03/12/2026", "Party A", "₹ 499.50", "FALSE"],
    ["", "", "", "FALSE"],
    ["", "", "0", "FALSE"],
]
SCORES = [["Doer", "Planned", "Actual"], ["Asha", "12", "9"], ["Ravi", "7", "7"]]
BOOK = {"How to use": HELP, "Orders 2026": LAYOUT_A, "Copy of Orders": LAYOUT_A, "Score": SCORES, "Rules": RULES,
        "Cheques": CHEQUES, "Chart data": []}


def grid(rows):
    return [list(map(str, r)) for r in rows]


@pytest.fixture
def book(monkeypatch):
    """One set-up system and one waiting for setup in Production, one in Store; all with BOOK as their sheet."""
    for t in ("dept_systems", "departments"):
        db.execute(f"DELETE FROM {t}")
    for t in ("dept_stage_jobs", "dept_weekly_scores"):
        db.execute(f"DELETE FROM warehouse.{t}")
    db.execute("DELETE FROM skills WHERE id LIKE 'sys-%%'")
    store.set_setting(dp.MASTER_KEY, {"added_by": ADMIN})
    state = {"book": dict(BOOK), "closed": set(), "full": [], "heads": 0}

    def opened(system):
        if (system["source"], system["spreadsheet_id"]) in state["closed"] or system["source"] in state["closed"]:
            raise ToolInputError(f"no access from {system['source']}")
        return state["book"]

    async def tabs(system):
        return list(opened(system))

    async def reader(system):
        b = opened(system)
        state["full"].append(system.get("tab") or "")
        return [list(r) for r in b[system.get("tab") or next(iter(b))]]

    async def heads(system, names, raw=False):
        b = opened(system)
        state["heads"] += 1
        return {t: [list(r) for r in b[t][:dp.HEAD_ROWS]] if raw else grid(b[t][:dp.HEAD_ROWS]) for t in names}

    async def shown(system):
        return grid(opened(system)[system["tab"]])

    monkeypatch.setattr(dp, "TABS", tabs)
    monkeypatch.setattr(dp, "READER", reader)
    monkeypatch.setattr(dp, "HEADS", heads)
    monkeypatch.setattr(dp, "SHOWN", shown)
    monkeypatch.setattr(dp, "_today", lambda: date(2026, 12, 10))
    prod, store_dept = dp.add_department("Production"), dp.add_department("Store")
    ready = dp.add_system(prod["id"], name="Order FMS", kind="fms", source="shared", spreadsheet_id="SA",
                          tab="Orders 2026", layout=fms_layout.detect(LAYOUT_A), added_by=ADMIN)
    asyncio.run(dp.first_read(ready["id"]))
    state["order"] = ready["id"]
    for key, dept, name in (("pending", prod, "Payment FMS"), ("spare", store_dept, "Spare FMS")):
        s = dp.add_system(dept["id"], name=name, kind="link", link=f"https://docs.google.com/spreadsheets/d/{key}-sheet-01/edit",
                          added_by=ADMIN)
        db.execute("UPDATE dept_systems SET spreadsheet_id=%s, format='FMS' WHERE id=%s", (f"{key}-sheet-01", s["id"]))
        state[key] = s["id"]
    state.update(full=[], heads=0)
    token = access.CURRENT.set(Person("ramesh@bhaskarsilkmills.in", False, {"chat": "view", "fms": "view"}, (prod["id"],)))
    yield state
    access.CURRENT.reset(token)


def row(sid):
    return db.rows("SELECT * FROM dept_systems WHERE id=%s", (sid,))[0]


def ask(**args):
    return asyncio.run(fms_chat.fms_sheet_tab(args))


# ---- headings ------------------------------------------------------------------------------------

@pytest.mark.parametrize("plan, actual", [("Plan Dt", "Actual Dt"), ("Planned Time", "Actual Time"),
                                          ("PLANNED DATE & TIME", "ACTUAL DATE & TIME"), ("Plan Date/Time", "Actual Date/Time"),
                                          ("Planned\nDate", "Actual\nDate"), ("Planned Timestamp", "Actual Timestamp")])
def test_more_ways_to_write_plan_and_actual(plan, actual):
    lay = fms_layout.detect([["", "S1 - CRR - CRM team"], ["Lot", plan, actual], ["L1", "01/12/2026", ""]])
    assert [(s["plan_col"], s["actual_col"]) for s in lay["stages"]] == [(1, 2)]


@pytest.mark.parametrize("word", ["Planning", "Plan Name", "Plan No", "Planned Qty", "Target Date", "Due Date"])
def test_other_headings_are_not_a_plan_date(word):
    with pytest.raises(ValueError, match="No stage blocks found"):
        fms_layout.detect([["Lot", word, "Actual"], ["L1", "01/12/2026", ""]])


def test_date_and_time_columns_are_one_stage():
    lay = fms_layout.detect([["Lot", "Planned Date", "Planned Time", "Actual Date", "Actual Time", "Plan", "Actual"],
                             ["L1", "01/12/2026", "10:00", "", "", "02/12/2026", ""]])
    assert [(s["plan_col"], s["actual_col"]) for s in lay["stages"]] == [(1, 3), (5, 6)]


def test_heading_row_far_down():
    lay = fms_layout.detect([["Note"]] * 24 + [["Lot", "Plan", "Actual"], ["L1", "01/12/2026", ""]])
    assert lay["header_row"] == 25


def test_a_stage_without_actual_is_left_out_and_named():
    lay = fms_layout.detect([["", "S1 - CRR - CRM team", "", "S2 - Dispatch - Store Team"],
                             ["Lot", "Plan", "Actual", "Plan", "Remarks"], ["L1", "01/12/2026", "", "02/12/2026", ""]])
    assert [s["name"] for s in lay["stages"]] == ["S1 - CRR"]
    assert lay["left_out"] == ["S2 - Dispatch"]
    assert "left_out" not in fms_layout.detect(LAYOUT_A)


# ---- finding the stages ----------------------------------------------------------------------------

def test_propose_looks_in_every_tab_and_reads_only_the_chosen_one(book):
    p = asyncio.run(dp.propose(book["pending"]))
    assert p["tab"] == "Orders 2026" and p["jobs"] == 4 and p["also"] == ["Copy of Orders"]
    assert book["heads"] == 1 and book["full"] == ["Orders 2026"]


def test_stages_in_a_tab_that_used_to_be_skipped(book):
    book["book"] = {**{f"Party {i}": CHEQUES for i in range(30)}, "Data": LAYOUT_A}
    assert asyncio.run(dp.propose(book["pending"]))["tab"] == "Data"


def test_a_score_tab_with_counts_is_not_taken(book):
    book["book"] = {"How to use": HELP, "Score": SCORES}
    p = asyncio.run(dp.propose(book["pending"]))
    assert "No stage blocks found" in p["error"] and p["opened"] is True and p["tabs"] == ["How to use", "Score"]


def test_the_reason_names_the_tab_that_came_close(book):
    no_actual = [["Lot", "Plan", "Remarks"], ["L1", "01/12/2026", ""]]
    book["book"] = {"How to use": HELP, "Orders": no_actual, "Cheques": CHEQUES}
    error = asyncio.run(dp.propose(book["pending"]))["error"]
    assert "all 3 tabs" in error and "'Orders'" in error and "no Actual column" in error
    assert "How to use" in error and "Cheques" in error


def test_a_sheet_that_does_not_open_is_not_called_empty(book):
    book["closed"] = {"shared", "mine"}
    p = asyncio.run(dp.propose(book["pending"]))
    assert p["opened"] is False and "no access from shared" in p["error"] and "no access from mine" in p["error"]
    assert "No stage blocks" not in p["error"]
    out = next(s for d in dp.panel()["departments"] for s in d["systems"] if s["id"] == book["pending"])
    assert out["proposal"]["opened"] is False


def test_preview_without_a_tab_finds_it(book):
    out = asyncio.run(dp.preview("SA", "", "shared", ADMIN))
    assert (out["tab"], out["source"], len(out["stages"]), out["jobs"]) == ("Orders 2026", "shared", 2, 4)
    assert out["tabs"] == list(BOOK) and out["also"] == ["Copy of Orders"]
    one = asyncio.run(dp.preview("SA", "copy of orders", "shared", ADMIN))
    assert one["tab"] == "Copy of Orders" and one["tabs"] == list(BOOK)
    with pytest.raises(ValueError, match="'Cheques'"):
        asyncio.run(dp.preview("SA", "Cheques", "shared", ADMIN))
    with pytest.raises(ValueError, match="no tab 'Nope'.*Orders 2026"):
        asyncio.run(dp.preview("SA", "Nope", "shared", ADMIN))


def test_preview_of_a_pasted_link_tries_the_persons_own_drive(book):
    book["closed"] = {"shared"}
    assert asyncio.run(dp.preview("SA", "", "shared", OTHER))["source"] == "mine"
    book["closed"] = {"shared", "mine"}
    with pytest.raises(ValueError, match="did not open"):
        asyncio.run(dp.preview("SA", "", "shared", OTHER))


def test_a_sheet_from_own_drive_is_read_later_with_that_persons_login(book, client, monkeypatch):
    from app import auth
    monkeypatch.setenv("ADMIN_EMAILS", f"{ADMIN},{OTHER}")
    seen = []

    async def reader(system):
        seen.append(system["added_by"])
        return [list(r) for r in LAYOUT_A]

    monkeypatch.setattr(dp, "READER", reader)
    r = client.put(f"/api/fms/systems/{book['pending']}/setup", headers={"authorization": "Bearer " + auth.make_token(OTHER)[0]},
                   json={"source": "mine", "spreadsheet_id": "pending-sheet-01", "tab": "Orders 2026",
                         "layout": fms_layout.detect(LAYOUT_A)})
    assert r.status_code == 200 and r.json()["refresh"]["ok"], r.text
    assert row(book["pending"])["added_by"] == OTHER and set(seen) == {OTHER}


# ---- the Google readers -------------------------------------------------------------------------------

def test_tops_of_all_tabs_are_read_in_batches(monkeypatch):
    calls = []

    def fake(url, params, raw):
        calls.append(params)
        if "values:batchGet" in url:
            return {"valueRanges": [{"values": [[r]]} for r in params["ranges"]]}
        return {"sheets": [{"properties": {"title": f"T{i}", "gridProperties": {"rowCount": 9}}} for i in range(60)]
                + [{"properties": {"title": "Chart", "sheetType": "OBJECT"}}]}

    token = mydrive.FAKE.set(fake)
    try:
        sheet = {"spreadsheet_id": "sheet-0000000001", "source": "mine", "added_by": ADMIN}
        names = asyncio.run(dp._tabs(sheet))
        assert len(names) == 60 and "Chart" not in names and len(calls) == 1
        out = asyncio.run(dp._heads(sheet, names))
    finally:
        mydrive.FAKE.reset(token)
    assert out["T59"] == [["'T59'!A1:ZZ40"]] and len(out) == 60
    assert len(calls) == 1 + 3  # 25 tabs a request


def test_shared_sheet_tops_and_shown_values(monkeypatch):
    calls = []

    async def call(server, tool, args, timeout=0):
        calls.append((tool, args))
        if tool == "sheet_info":
            return {"tabs": [{"tab": "FMS", "rows": 50}, {"tab": "Chart", "rows": 0}]}
        if tool == "sheet_cells_get":
            return {"ranges": [{"values": [[r]]} for r in args["ranges"]]}
        return {"columns": ["Date", "Column 2"], "rows": [["01/12/2026", "x"]]}

    monkeypatch.setattr(dp.mcp_hub, "call", call)
    sheet = {"spreadsheet_id": "SA", "source": "shared", "tab": "FMS"}
    assert asyncio.run(dp._tabs(sheet)) == ["FMS"]
    assert asyncio.run(dp._heads(sheet, ["FMS"])) == {"FMS": [["'FMS'!A1:ZZ40"]]}
    assert asyncio.run(dp._shown(sheet)) == [["Date", ""], ["01/12/2026", "x"]]
    assert calls[-1][1]["raw"] is False  # dates as the sheet shows them, not as serial numbers


# ---- Ask FMS -------------------------------------------------------------------------------------------

def test_the_bot_lists_every_tab_with_headings(book):
    out = ask(system="Order FMS")
    assert [t["tab"] for t in out["tabs"]] == list(BOOK)
    by = {t["tab"]: t for t in out["tabs"]}
    assert by["Cheques"]["headings"] == ["Date", "Party", "Amount", "Cleared"] and by["Cheques"]["header_row"] == 3
    assert by["Orders 2026"]["stages"] == 2 and "stages" not in by["Cheques"] and "stages" not in by["Score"]
    assert by["Chart data"]["headings"] == []
    assert out["system"] == "Order FMS" and out["fms_tab"] == "Orders 2026"


def test_the_bot_reads_any_tab(book):
    out = ask(system="Order FMS", tab="cheques")
    assert (out["tab"], out["header_row"], out["rows_filled"], out["truncated"]) == ("Cheques", 3, 3, False)
    assert out["columns"] == ["Date", "Party", "Amount", "Cleared"]
    assert out["rows"][0] == {"row": 4, "cells": ["01/12/2026", "Party A", "1,500.50", "TRUE"]}
    assert [r["row"] for r in out["rows"]] == [4, 5, 7]  # sheet row numbers; the rows filled down in advance are not entries
    assert [r["row"] for r in ask(system="Order FMS", tab="Cheques", limit=1, last=True)["rows"]] == [7]


def test_the_bot_finds_rows_and_adds_up_exactly(book):
    out = ask(system="Order FMS", tab="Cheques", find="party a")
    assert out["rows_found"] == 2 and [r["row"] for r in out["rows"]] == [4, 7]
    assert ask(system="Order FMS", tab="Cheques", column="Party", value="party b")["rows_found"] == 1
    total = ask(system="Order FMS", tab="Cheques", sum_columns=["Amount"], group_by="Party")
    assert total["totals"]["grand_total"] == {"rows": 3, "Amount": 4000.0}
    assert total["totals"]["groups"][0] == {"group": "Party A", "rows": 2, "Amount": 2000.0} and "rows" not in total
    assert ask(system="Order FMS", tab="Cheques", find="party a", sum_columns=["Amount"])["totals"]["grand_total"]["Amount"] == 2000.0
    with pytest.raises(ToolInputError, match="Columns: Date, Party"):
        ask(system="Order FMS", tab="Cheques", column="Nope", value="x")


def test_repeated_headings_carry_their_stage(book):
    cols = ask(system="Order FMS", tab="Orders 2026")["columns"]
    assert "S1 - CRR: Plan" in cols and "S2 - Dispatch: Plan" in cols and "Party" in cols
    assert len(cols) == len(set(cols))


def test_a_system_waiting_for_setup_is_read_too(book):
    book["closed"] = {"shared"}  # it opens only with the login of the admin who connected the system list
    out = ask(system="Payment FMS")
    assert out["fms_tab"] == "" and len(out["tabs"]) == len(BOOK)
    assert ask(system="Payment FMS", tab="Rules")["rows_filled"] == 2
    book["closed"] = {"shared", "mine"}
    with pytest.raises(ToolInputError, match="Payment FMS did not open"):
        ask(system="Payment FMS")


def test_only_own_departments_and_clear_mistakes(book):
    for bad in ({"system": "Spare FMS"}, {"system": "Spare FMS", "tab": "Cheques"}):
        with pytest.raises(ToolInputError):
            ask(**bad)
    with pytest.raises(ToolInputError, match="no tab 'Salary'.*Cheques"):
        ask(system="Order FMS", tab="Salary")
    db.execute("UPDATE dept_systems SET spreadsheet_id='' WHERE id=%s", (book["pending"],))
    with pytest.raises(ToolInputError, match="no Google Sheet"):
        ask(system="Payment FMS")


def test_an_empty_tab_and_a_big_tab(book):
    assert ask(system="Order FMS", tab="Chart data")["rows_filled"] == 0
    book["book"]["Big"] = [["No", "Note"], *([str(i), "x" * 400] for i in range(1, 2001))]
    out = ask(system="Order FMS", tab="Big", limit=40)
    assert out["rows_filled"] == 2000 and out["truncated"] is True and 0 < len(out["rows"]) < 41
    assert len(json.dumps(out, ensure_ascii=False)) < 11_000
    last = ask(system="Order FMS", tab="Big", limit=40, last=True)
    assert last["rows"][-1]["row"] == 2001  # cut from the older side when the newest were asked for


def test_formulas_of_any_tab(book, monkeypatch):
    asked = []

    class Sheet:
        async def get(self, sid, ranges):
            asked.append(ranges)
            return {"ranges": [{"values": grid([CHEQUES[int(r.split(":")[1]) - 1]]), "formulas": [["", "", "=B4*2"]]} for r in ranges]}

    monkeypatch.setattr(fms_chat, "sheet_io", lambda system: Sheet())
    for system in ("Order FMS", "Payment FMS"):
        out = asyncio.run(fms_chat.fms_sheet_rows({"system": system, "tab": "cheques", "rows": [4]}))
        assert out["tab"] == "Cheques" and out["header_row"] == 3
        assert next(c for c in out["rows"][0]["cells"] if c["col"] == "C")["formula"] == "=B4*2"
    assert asked[0] == ["'Cheques'!2:3", "'Cheques'!4:4"]
    with pytest.raises(ToolInputError, match="tab"):  # not set up: it must say which tab
        asyncio.run(fms_chat.fms_sheet_rows({"system": "Payment FMS", "rows": [4]}))


def test_systems_are_found_by_a_tab_name(book):
    asyncio.run(dp.propose(book["pending"]))
    got = fms_chat.fms_systems({"query": "cheques"})["systems"]
    assert {s["name"] for s in got} == {"Order FMS", "Payment FMS"} and got[0]["tabs"] == list(BOOK)
    assert "tabs" not in fms_chat.fms_systems({})["systems"][0]


def test_the_tool_is_offered_with_fms_view_and_the_bot_knows_it(book):
    names = {t.spec.name for t in tools.enabled_tools()}
    assert "fms_sheet_tab" in names and tools.module_for(tools.FMS_TOOLS["fms_sheet_tab"]) == ("fms", "view")
    access.CURRENT.set(Person("ramesh@bhaskarsilkmills.in", False, {"chat": "view"}, ()))
    assert "fms_sheet_tab" not in {t.spec.name for t in tools.enabled_tools()}
    assert "fms_sheet_tab" in store.FMS_INSTRUCTIONS
    store.execute("UPDATE bots SET instructions=%s WHERE id='fms'", (store.FMS_INSTRUCTIONS_2026_12_22,))
    store.init()
    assert store.rows("SELECT instructions FROM bots WHERE id='fms'")[0]["instructions"] == store.FMS_INSTRUCTIONS


def test_serial_numbers_filled_down_are_not_entries(book):
    book["book"]["Visits"] = [["Sr. No.", "Party", "Done"], ["1", "Party A", "TRUE"], ["2", "", "FALSE"], ["3", "", "FALSE"]]
    assert ask(system="Order FMS", tab="Visits")["rows_filled"] == 1


def test_the_tab_list_names_each_heading_once(book):
    by = {t["tab"]: t for t in ask(system="Order FMS")["tabs"]}
    heads = by["Orders 2026"]["headings"]
    assert heads.count("Plan") == 1 and len(heads) == len(set(heads))


def test_whose_login_failed_is_said_right(book):
    book["closed"] = {"shared", "mine"}
    with pytest.raises(ToolInputError, match="Login of the admin who connected it: no access from mine"):
        ask(system="Payment FMS")
    with pytest.raises(ValueError, match="Your Google login: no access from mine"):
        asyncio.run(dp.preview("SA", "", "shared", OTHER))


def test_sheets_given_up_by_the_old_search_are_looked_at_again_once(book):
    old = json.dumps({"error": "No stage blocks found: ...", "at": 1})
    db.execute("UPDATE dept_systems SET proposal=%s WHERE id=ANY(%s)", (old, [book["pending"], book["spare"]]))
    assert asyncio.run(dp.autodetect_all(only_new=True)) == {"total": 2, "found": 2, "failed": 0}
    book["closed"] = {"shared", "mine"}
    asyncio.run(dp.propose(book["pending"]))
    assert asyncio.run(dp.autodetect_all(only_new=True))["total"] == 0  # looked at by the new search: not again and again


# ---- dates as they are, not as they look ----------------------------------------------------------------

def test_a_sheet_from_someones_own_drive_gives_real_dates():
    calls = []

    def fake(url, params, raw):
        calls.append(params)
        if "values:batchGet" in url:
            return {"valueRanges": [{"values": [["Plan "], [46361]]} for _ in params["ranges"]]}
        if "/values/" in url:
            shown = params["valueRenderOption"] == "FORMATTED_VALUE"
            return {"values": [["Plan ", "Actual", "Qty"], ["12/5/2026" if shown else 46361, "", "7" if shown else 7]]}
        return {"sheets": [{"properties": {"title": "FMS", "gridProperties": {"rowCount": 9}}}]}

    sheet = {"spreadsheet_id": "sheet-0000000001", "source": "mine", "added_by": ADMIN, "tab": "FMS"}
    token = mydrive.FAKE.set(fake)
    try:
        assert asyncio.run(dp._read(sheet)) == [["Plan", "Actual", "Qty"], [46361, "", 7]]
        assert asyncio.run(dp._shown(sheet))[1] == ["12/5/2026", "", "7"]
        assert asyncio.run(dp._heads(sheet, ["FMS"], raw=True)) == {"FMS": [["Plan"], [46361]]}
        assert calls[-1]["valueRenderOption"] == "UNFORMATTED_VALUE"
        asyncio.run(dp._heads(sheet, ["FMS"]))
        assert calls[-1]["valueRenderOption"] == "FORMATTED_VALUE"
    finally:
        mydrive.FAKE.reset(token)


def test_shared_sheet_tops_give_real_dates(monkeypatch):
    async def call(server, tool, args, timeout=0):
        return {"ranges": [{"values": [["24-Dec"]], "raw": [[46380]]} for _ in args["ranges"]]}

    monkeypatch.setattr(dp.mcp_hub, "call", call)
    sheet = {"spreadsheet_id": "SA", "source": "shared"}
    assert asyncio.run(dp._heads(sheet, ["FMS"], raw=True)) == {"FMS": [[46380]]}
    assert asyncio.run(dp._heads(sheet, ["FMS"])) == {"FMS": [["24-Dec"]]}


def test_the_form_and_the_review_name_cells_that_are_not_dates(book):
    odd = [list(r) for r in LAYOUT_A]
    odd[6][4] = "35/12/2026"
    book["book"] = {"FMS": odd}
    p = asyncio.run(dp.preview("SA", "", "shared", ADMIN))
    assert p["unparsed"] == 1 and p["unread"] == [{"cell": "E7", "text": "35/12/2026"}]
    asyncio.run(dp.propose(book["pending"]))
    assert dp._proposal_out(row(book["pending"])["proposal"])["unread"] == p["unread"]


def test_the_bot_is_told_when_a_tab_writes_the_month_first(book):
    book["book"]["Visits"] = [["Date", "Party"], ["12/05/2026", "Party A"], ["12/24/2026", "Party B"]]
    assert "month first" in ask(system="Order FMS", tab="Visits")["dates"]
    assert "dates" not in ask(system="Order FMS", tab="Cheques")
