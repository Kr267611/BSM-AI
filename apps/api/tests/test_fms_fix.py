"""Ask FMS finds what is wrong in a system's sheet and corrects cells after an approval card.

Made-up sheet in a fake Google Sheet: stage headings repeat ("Planned", "Actual"), as in the company's sheets."""
import asyncio
from datetime import date

import pytest
from sheet_fakes import FakeSheetIO

from app import access, db, departments as dp, drive_edit, fms_chat, fms_fix, fms_layout, google_login, orchestrator, sheet_edit, store, tools
from app.access import Person
from app.errors import ToolInputError
from app.sheet_plan import shifted

ADMIN, ME = "boss@bhaskarsilkmills.in", "ramesh@bhaskarsilkmills.in"
GRID = [["", "", "S1 - Call - Asha", "", "", "S2 - Pack - Ravi", "", ""],
        ["Lot", "Party", "Planned", "Actual", "Status", "Planned", "Actual", "Status"],
        ["L1", "Party A", "01/12/2026", "02/12/2026", "Done", '=IF(D3="","",D3+1)', "", ""],
        ["L2", "Party B", "02/12/2026", "12/004/2026", "Done", "#REF!", "", ""],
        ["L3", "Party C", "03/12/2026", "", "", '=IF(D5="","",D5+1)', "", ""],
        ["", "", "", "", "", "", "", ""]]


# ---- formulas moved to another row -----------------------------------------------------------------

@pytest.mark.parametrize("formula, by, out", [
    ('=IF(D3="","",D3+1)', 2, '=IF(D5="","",D5+1)'),
    ("=WORKDAY(G9,TAT!$C$4,Holidays!A2:A40)", 1, "=WORKDAY(G10,TAT!$C$4,Holidays!A3:A41)"),
    ('=IF(A7="D7 late",LOG10(B7),$C7)', -3, '=IF(A4="D7 late",LOG10(B4),$C4)'),
    ("=VLOOKUP(B7,'Q3 2026'!A:C,2,0)", 1, "=VLOOKUP(B8,'Q3 2026'!A:C,2,0)"),
    ("plain text D3", 1, "plain text D3")])
def test_a_formula_copied_to_another_row(formula, by, out):
    assert shifted(formula, by) == out


def test_a_formula_that_would_leave_the_sheet_is_refused():
    with pytest.raises(ValueError):
        shifted("=A2+1", -3)


@pytest.mark.parametrize("typed, out", [
    ("05/12/2026", "2026-12-05"), ("5-12-26", "2026-12-05"), ("05.12.2026 14:30", "2026-12-05 14:30"), ("2026-12-05", "2026-12-05"),
    ("35/12/2026", "35/12/2026"), ("L-12/26", "L-12/26"), (" Done ", "Done"), (None, "")])
def test_dates_are_written_year_first(typed, out):
    assert fms_fix._written(typed) == out


# ---- the tools ---------------------------------------------------------------------------------------

@pytest.fixture
def fix(monkeypatch):
    for t in ("dept_systems", "departments", "sheet_plans", "sheet_changes"):
        db.execute(f"DELETE FROM {t}")
    db.execute("DELETE FROM warehouse.dept_stage_jobs")
    db.execute("DELETE FROM skills WHERE id LIKE 'sys-%%'")
    io = FakeSheetIO([list(r) for r in GRID], name="Order book 2026", sid="SA", tab="FMS")
    io.sheets["SA"]["tabs"]["Data Feeder"] = [["=today()"], ["FMS/Task", "Current Week Planned"], ["TOTAL", "#NAME?"],
                                              ['=QUERY(FMS!A3:H,"SELECT D,E WHERE D IS NOT NULL")']]
    io.logins = []
    cell, put = io.cell, io.put
    io.cell, io.put = lambda a1, sid="SA": cell(a1, sid), lambda a1, v, sid="SA": put(a1, v, sid)

    def cells(tab):
        return [["02/12/2026" if str(v).startswith("=") else v for v in r] for r in io.sheets["SA"]["tabs"][tab]]

    async def reader(s):
        return cells(s["tab"])

    async def heads(s, tabs, raw=False):
        return {t: cells(t)[:dp.HEAD_ROWS] for t in tabs}

    async def names(s):
        return list(io.sheets["SA"]["tabs"])

    async def formulas(s, tabs):
        return {t: io.sheets["SA"]["tabs"][t] for t in tabs}

    def own_drive(email):
        io.logins.append(email)
        return io
    for name, fn in (("READER", reader), ("SHOWN", reader), ("HEADS", heads), ("TABS", names), ("FORMULAS", formulas)):
        monkeypatch.setattr(dp, name, fn)
    monkeypatch.setattr(sheet_edit, "IO", io)
    monkeypatch.setattr(drive_edit, "UserSheetIO", own_drive)
    monkeypatch.setattr(dp, "_today", lambda: date(2026, 12, 10))
    monkeypatch.setattr(google_login, "drive_connected", lambda email: email == ME)
    monkeypatch.setattr(google_login, "can_edit_drive", lambda email: email == ME)
    d, other = dp.add_department("Production"), dp.add_department("Store")
    for dept, name in ((d, "Order FMS"), (other, "Spare FMS")):
        s = dp.add_system(dept["id"], name=name, kind="fms", source="shared", spreadsheet_id="SA" if dept is d else "SB", tab="FMS",
                          layout=fms_layout.detect(GRID), added_by=ADMIN)
        if dept is d:
            io.system, io.dept = s["id"], d["id"]
    sheet_edit.RUN.set({"run_id": "r1", "previews": 0})
    be(io)
    login = google_login.CURRENT_USER.set(ME)
    yield io
    google_login.CURRENT_USER.reset(login)


def be(io, **modules):
    access.CURRENT.set(Person(ME, False, modules or {"chat": "view", "fms": "edit", "company_data": "view"}, (io.dept,)))


def preview(*changes, **more):
    return asyncio.run(fms_fix.fms_fix_preview({"system": "Order FMS", "changes": list(changes), **more}))


def apply(plan_id):
    async def run():
        out = await fms_fix.fms_fix_apply({"plan_id": plan_id})
        await asyncio.gather(*fms_fix.RUNNING)
        return out
    return asyncio.run(run())


@pytest.mark.db
def test_what_is_wrong_in_one_system(fix):
    out = asyncio.run(fms_fix.fms_problems({"system": "order"}))
    assert out["system"] == "Order FMS" and out["tabs"] == ["FMS"] and out["jobs"] == 5
    by = {(p["tab"], p["fault"]): p for p in out["problems"]}
    assert by["FMS", "not a date"]["cells"] == [{"cell": "D4", "text": "12/004/2026", "planned": "2026-12-02"}]
    assert by["FMS", "formula error #REF!"]["cells"] == [{"cell": "F4"}]
    assert by["FMS", "the company's own score reads the wrong columns"]["reads"] == "D:E (Actual, Status)"
    assert by["Data Feeder", "the company's own score shows #NAME?"]["count"] == 1
    assert "fms_fix_preview" in out["next"]


@pytest.mark.db
def test_a_viewer_is_not_told_about_a_tool_they_do_not_have(fix):
    be(fix, chat="view", fms="view")
    assert "fms_fix_preview" not in str(asyncio.run(fms_fix.fms_problems({"system": "Order FMS"})))


@pytest.mark.db
def test_a_system_not_set_up_yet_is_looked_into_too(fix):
    db.execute("UPDATE dept_systems SET layout='', tab='', kind='link', format='FMS' WHERE id=%s", (fix.system,))
    out = asyncio.run(fms_fix.fms_problems({"system": "Order FMS"}))
    assert out["tabs"] == ["FMS"] and any(p["fault"] == "not a date" for p in out["problems"])
    fix.sheets["SA"]["tabs"] = {"Notes": [["Lot", "Planned", "Remarks"], ["L1", "01/12/2026", ""]]}
    out = asyncio.run(fms_fix.fms_problems({"system": "Order FMS"}))
    assert out["tabs"] == [] and "no Actual column" in out["problems"][0]["fault"]


@pytest.mark.db
def test_every_system_at_once_from_what_was_read_last(fix):
    asyncio.run(dp.refresh_system(fix.system))
    out = asyncio.run(fms_fix.fms_problems({}))
    assert [(s["system"], s["problems"]) for s in out["systems"]] == [("Order FMS", ["2 Plan / Actual cells are not dates"])]
    db.execute("UPDATE dept_systems SET last_error='File not found' WHERE id=%s", (fix.system,))
    assert "File not found" in asyncio.run(fms_fix.fms_problems({}))["systems"][0]["problems"][0]


@pytest.mark.db
def test_one_cell_of_one_stage_is_corrected(fix):
    out = preview({"rows": [4], "column": "S1 - Call: Actual", "value": "05/12/2026"})
    assert out["status"] == "ready" and out["tab"] == "FMS" and out["warnings"] == []
    r, = out["rows"]
    assert (r["cell"], r["key"], r["column"], r["before_value"], r["after"]) == (
        "'FMS'!D4", "L2 | Party B", "S1 - Call: Actual", "12/004/2026", "2026-12-05")  # a date Google reads the same everywhere
    assert fix.set_calls == 0
    done = apply(out["plan_id"])
    assert done["status"] == "applied" and fix.cell("'FMS'!D4") == "2026-12-05"
    assert db.rows("SELECT actual_date FROM warehouse.dept_stage_jobs WHERE row_no=4 AND stage='S1 - Call'") == [{"actual_date": date(2026, 12, 5)}]
    assert store.rows("SELECT user_email FROM sheet_changes")[0]["user_email"] == ME


@pytest.mark.db
def test_a_broken_formula_is_copied_from_a_good_row(fix):
    out = preview({"rows": [4], "column": "F", "same_as_row": 3})
    assert out["rows"][0]["after"] == '=IF(D4="","",D4+1)' and out["rows"][0]["column"] == "S2 - Pack: Planned"
    with pytest.raises(ToolInputError, match="row 6 is empty"):
        preview({"rows": [4], "column": "F", "same_as_row": 6})


@pytest.mark.db
def test_what_the_card_warns_about(fix):
    out = preview({"rows": [3], "column": "S2 - Pack: Planned", "value": "2026-12-09"},
                  {"rows": [5], "column": "S1 - Call: Actual", "value": "2026-12-25"},
                  {"rows": [5], "column": "S1 - Call: Status", "value": "Finished"},
                  {"rows": [3], "column": "S2 - Pack: Actual", "value": "Yes"},
                  {"rows": [2], "column": "A", "value": "Lot No"})
    assert out["status"] == "ready" and len(out["rows"]) == 5
    text = " / ".join(out["warnings"])
    assert "F3 has a formula; it would be replaced by a value" in text
    assert "D5: 25 Dec 2026 is in the future" in text
    assert "E5: 'Finished' is not used in this column yet. Used there: Done" in text
    assert "G3: 'Yes' is not a date, so the job stays pending" in text
    assert "A2 is a heading" in text


@pytest.mark.db
def test_changes_that_are_not_clear_are_refused(fix):
    for change, why in (
            ({"rows": [4], "column": "Actual", "value": "2026-12-05"}, r"S1 - Call: Actual \(D\), S2 - Pack: Actual \(G\)"),
            ({"rows": [4], "column": "Dispatch", "value": "x"}, r"Columns: Lot \(A\), Party \(B\)"),
            ({"rows": [4], "column": "ZZ", "value": "x"}, r"Columns: Lot \(A\), Party \(B\)"),
            ({"rows": [1], "column": "A", "value": "x"}, "above the heading row"),
            ({"rows": [6], "column": "A", "value": "x"}, "Row 6 is empty"),
            ({"rows": [900], "column": "A", "value": "x"}, "Row 900 is empty"),
            ({"rows": [], "column": "A", "value": "x"}, "row numbers"),
            ({"rows": [4], "column": "A"}, "value or same_as_row"),
            ({"rows": list(range(3, 60)), "column": "A", "value": "x"}, "at most 50")):
        with pytest.raises(ToolInputError, match=why):
            preview(change)
    with pytest.raises(ToolInputError, match="twice"):
        preview({"rows": [4], "column": "A", "value": "x"}, {"rows": [4, 5], "column": "Lot", "value": "y"})
    assert store.rows("SELECT * FROM sheet_plans") == []


@pytest.mark.db
def test_three_cards_for_one_question_at_most(fix):
    for _ in range(3):
        preview({"rows": [4], "column": "A", "value": "x"})
    with pytest.raises(ToolInputError, match="ask the user"):
        preview({"rows": [4], "column": "A", "value": "x"})


@pytest.mark.db
def test_only_own_departments_and_only_with_edit(fix):
    with pytest.raises(ToolInputError):
        asyncio.run(fms_fix.fms_fix_preview({"system": "Spare FMS", "changes": [{"rows": [4], "column": "A", "value": "x"}]}))
    names = {"fms_fix_preview", "fms_fix_apply"}
    assert names < {t.spec.name for t in tools.enabled_tools(user_email=ME)}
    plan = preview({"rows": [4], "column": "A", "value": "x"})["plan_id"]
    be(fix, chat="view", fms="view", company_data="view")
    offered = {t.spec.name for t in tools.enabled_tools(user_email=ME)}
    assert "fms_problems" in offered and not names & offered
    access.CURRENT.set(Person(ME, False, {"chat": "view", "fms": "edit", "company_data": "view"}, ()))  # the department was taken away
    assert "another department" in tools.FMS_TOOLS["fms_fix_apply"].precheck({"plan_id": plan})
    assert apply(plan)["status"] == "not_allowed" and fix.set_calls == 0


@pytest.mark.db
def test_a_shared_sheet_needs_company_data_as_every_change_there_does(fix):
    be(fix, chat="view", fms="edit")
    with pytest.raises(ToolInputError, match="Company data"):
        preview({"rows": [4], "column": "A", "value": "x"})


@pytest.mark.db
def test_a_sheet_from_someones_drive_is_changed_with_the_persons_own_login(fix, monkeypatch):
    """The admin's login reads the sheet for everybody; it never writes for somebody else."""
    db.execute("UPDATE dept_systems SET source='mine' WHERE id=%s", (fix.system,))
    be(fix, chat="view", fms="edit", drive_changes="view")
    with pytest.raises(ToolInputError, match="Drive changes"):
        preview({"rows": [4], "column": "A", "value": "L2b"})
    be(fix, chat="view", fms="edit", drive_changes="edit")
    plan = preview({"rows": [4], "column": "A", "value": "L2b"})["plan_id"]
    assert apply(plan)["status"] == "applied" and set(fix.logins) == {ME}
    card = fms_fix.card(plan)
    assert card["spreadsheet"] == "Order FMS" and card["count"] == 1

    async def closed(sid, ranges):
        raise drive_edit.HttpError(404, "not found")
    monkeypatch.setattr(fix, "get", closed)
    with pytest.raises(ToolInputError, match="Your own Google login can't open the sheet of Order FMS"):
        preview({"rows": [4], "column": "A", "value": "x"})
    monkeypatch.setattr(google_login, "drive_connected", lambda email: False)
    with pytest.raises(ToolInputError, match="Connect your Google Drive"):
        preview({"rows": [4], "column": "A", "value": "x"})


@pytest.mark.db
def test_somebody_elses_card_is_not_applied(fix):
    plan = preview({"rows": [4], "column": "A", "value": "x"})["plan_id"]
    db.execute("UPDATE sheet_plans SET user_email='other@example.com'")
    assert apply(plan)["status"] == "missing" and fix.set_calls == 0


@pytest.mark.db
def test_a_corrected_date_can_be_undone(fix):
    """Written as 2026-12-05, shown by the sheet as 05/12/2026: the same date, so nobody changed it since."""
    plan = preview({"rows": [4], "column": "S1 - Call: Actual", "value": "2026-12-05"})["plan_id"]
    apply(plan)
    fix.put("'FMS'!D4", "05/12/2026")
    assert asyncio.run(sheet_edit.undo(plan, fix, ME))["status"] == "applied" and fix.cell("'FMS'!D4") == "12/004/2026"


@pytest.mark.db
def test_a_date_that_the_sheet_keeps_as_text_is_reported(fix):
    fix.plain_text = True
    out = apply(preview({"rows": [4], "column": "D", "value": "2026-12-05"})["plan_id"])
    assert out["status"] == "applied" and out["kept_as_text"] == ["'FMS'!D4"] and "format of these cells to Date" in str(out["steps"])


@pytest.mark.db
def test_a_column_filled_by_one_formula_is_left_alone(fix):
    for r in (3, 4, 5):
        fix.put(f"'FMS'!B{r}", "")
    fix.put("'FMS'!B3", "=ARRAYFORMULA(VLOOKUP(A3:A,Parties!A:B,2,0))")
    with pytest.raises(ToolInputError, match="One formula in B3 fills the whole column B"):
        preview({"rows": [4], "column": "Party", "value": "Party X"})
    fix.put("'FMS'!B5", "=FILTER(Parties!B:B,Parties!A:A=A5)")  # one formula per row
    assert preview({"rows": [4], "column": "Party", "value": "Party X"})["status"] == "ready"


@pytest.mark.db
def test_a_value_that_is_there_already_makes_no_card(fix):
    with pytest.raises(ToolInputError, match="nothing to change"):
        preview({"rows": [3], "column": "E", "value": "Done"})


@pytest.mark.db
def test_a_formula_that_is_broken_itself_is_not_copied(fix):
    fix.put("'FMS'!F4", "#REF!")
    with pytest.raises(ToolInputError, match="row 4 has only the value '#REF!'"):
        preview({"rows": [5], "column": "F", "same_as_row": 4})


def test_the_write_always_has_a_card_and_auto_may_skip_it_like_other_sheet_writes():
    t = tools.FMS_TOOLS["fms_fix_apply"]
    assert t.needs_approval and t.fixed_input and t.card and t.auto({}) is True
    assert not tools.FMS_TOOLS["fms_fix_preview"].needs_approval
    assert tools.module_for(t) == ("fms", "edit") == tools.module_for(tools.FMS_TOOLS["fms_fix_preview"])
    assert tools.module_for(tools.FMS_TOOLS["fms_problems"]) == ("fms", "view")
    line = orchestrator._approval_summary("fms_fix_apply", {}, {"count": 2, "spreadsheet": "Order FMS", "tab": "FMS"})
    assert line == "2 changes to the sheet of Order FMS › FMS"


@pytest.mark.db
def test_the_bot_knows_the_new_tools():
    for word in ("fms_problems", "fms_fix_preview", "fms_fix_apply"):
        assert word in store.FMS_INSTRUCTIONS
    store.execute("UPDATE bots SET instructions=%s WHERE id='fms'", (store.FMS_INSTRUCTIONS_2026_12_24,))
    store.init()
    assert store.rows("SELECT instructions FROM bots WHERE id='fms'")[0]["instructions"] == store.FMS_INSTRUCTIONS
    assert fms_chat.TAB_DESCRIPTION and "fms_fix" in tools.FMS_TOOLS["fms_problems"].spec.description
