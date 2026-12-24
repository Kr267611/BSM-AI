"""How a system works, as its sheet says it: What / Who / How / When, statuses, rules, where Plan dates come from.
Made-up grids and names in the shapes the company's sheets have."""

import pytest

from app import fms_layout, fms_method, fms_skill


def grid(top, heads, *rows):
    return [*top, heads, *rows]


# The playbook's own shape: rows named in column A, a When row without a name, status and next stage per block.
BOOK = grid(
    [["46380", "", "Order FMS", "Stage 1", "", "", "", "", "Stage 2"],
     ["What", "Orders of the day", "", "Check the order with the party and write down the shade, the width and the date they want it on", "", "", "", "", "Give it to the master"],
     ["Who", "PC", "", "Asha", "", "", "", "", "Master"],
     ["How", "https://example.com/form", "From the ERP", "By phone", "", "", "", "", "-"],
     ["", "", "", "5th of month", "", "", "", "", 15.0]],
    ["Date", "Lot No", "FINAL STATUS", "Plan", "Actual", "Status", "Next Stage", "Delay", "Plan", "Actual", "Status", "Next Stage", "Delay"],
    ["2026-12-01", "L1", "S2 pending - Master", "2026-12-02", "2026-12-02", "Done", 2, 0, "2026-12-17", "", "", "", 0],
    ["2026-12-01", "L2", "CLOSED at S1 - PAYMENT ISSUE", "2026-12-02", "2026-12-02", "PAYMENT ISSUE", "CLOSED", 0, "", "", "", "", ""],
    ["2026-12-01", "L3", "S2 pending - Master", "2026-12-02", "2026-12-03", "done ", 2, 1, "2026-12-18", "", "", "", 0],
    ["2026-12-01", "L4", "", "2026-12-02", "", "", "", "", "", "", "", "", ""])
RULES = [["Key (auto)", "Stage", "Status", "Stage Move To", "Setting"],
         ["S1|Done", "S1", "Done", "2.0"], ["S1|PAYMENT ISSUE", "S1", "PAYMENT ISSUE", "CLOSED"], ["S2|GR", "S2", "GR", "3.0"]]


def read(values, title="FMS"):
    return fms_method.read(values, fms_layout.detect(values, title=title))


def test_the_rows_above_the_headings_say_what_the_system_and_each_stage_is():
    m = read(BOOK)
    assert m["lines"] == {"what": "Orders of the day", "who": "PC", "how": "From the ERP", "when": ""}  # a link is not a How
    one, two = m["stages"]
    assert (one["no"], one["who"], one["how"], one["when"]) == (1, "Asha", "By phone", "5th of month")
    assert one["what"].endswith("the date they want it on")  # the whole text; the stage's name is cut
    assert (two["no"], two["what"], two["who"], two["how"], two["when"], two["tat"]) == (2, "Give it to the master", "Master", "", "15 days", 15)
    assert m["row"] == ["Lot No"]


def test_a_stage_says_where_to_fill_in_and_which_statuses_people_use():
    one, two = read(BOOK)["stages"]
    assert one["fill"] == {"plan": "D", "actual": "E", "status": "F"}
    assert one["words"] == [{"text": "Done", "n": 2}, {"text": "PAYMENT ISSUE", "n": 1}] and one["texts"] == 2
    assert two["words"] == [] and two["texts"] == 0


def test_the_final_status_column_is_counted():
    assert read(BOOK)["final"] == {"name": "FINAL STATUS", "words": [{"text": "S2 pending - Master", "n": 2},
                                                                     {"text": "CLOSED at S1 - PAYMENT ISSUE", "n": 1}], "texts": 2}


def test_two_final_columns_the_one_that_says_more_is_taken():
    values = [r[:2] + ["Deliverd" if i > 5 else r[2] if i != 5 else "FINAL STATUS"] + [("Current Status" if i == 5 else r[2])] + r[3:] for i, r in enumerate(BOOK)]
    assert read(values)["final"]["name"] == "Current Status"


def test_many_different_texts_are_free_text():
    values = [*BOOK[:6], *([*BOOK[6][:5], f"called party {n}", *BOOK[6][6:]] for n in range(20))]
    one = read(values)["stages"][0]
    assert one["texts"] == 20 and one["words"] == []


def test_a_remarks_column_is_not_a_status_column():
    values = [[("Remarks" if c == "Status" else c) for c in r] for r in BOOK]
    one = read(values)["stages"][0]
    assert one["fill"]["status"] == "" and one["words"] == []


@pytest.mark.parametrize("cell, text, days", [
    (2, "2 days", 2), ("1", "1 day", 1), (1.0, "1 day", 1), (1 / 24, "1 hour", None), (0.0625, "1 hour 30 minutes", None), (0.46875, "by 11:15", None),
    ("11:15:00", "by 11:15", None), ("Daily", "Daily", None), (46380, "", None), ("", "", None), (0, "", None), ("On Delivery Date", "On Delivery Date", None),
    (0.5, "by 12:00", None), (2.5, "2.5 days", None)])
def test_the_time_a_stage_gets_in_words(cell, text, days):
    assert fms_method.time_given(cell) == (text, days)


def test_the_name_of_a_row_may_stand_inside_the_first_block():
    values = grid([["0173/", "", "Give it to security", "", "What", "Give it to QC"], ["Who", "", "Store", "", "Who", "Security"],
                   ["How", "", "In the sheet", "", "How", "By hand"], ["When", "", 0.46875, "", "When", 0.0625]],
                  ["Inward Date", "", "Planned", "Actual", "Status", "Planned", "Actual", "Status"],
                  ["2026-12-01", "", "2026-12-01", "2026-12-01", "Done", "2026-12-01", "", ""])
    m = read(values)
    assert [(s["what"], s["who"], s["how"], s["when"]) for s in m["stages"]] == [
        ("Give it to security", "Store", "In the sheet", "by 11:15"), ("Give it to QC", "Security", "By hand", "1 hour 30 minutes")]
    assert m["lines"] == {"what": "", "who": "", "how": "", "when": ""}


def test_a_doer_named_in_every_row_is_said_with_its_column():
    values = [["What", "", "", "Check it"], ["Who", "", "", "Master"], ["Date", "Lot No", "Master Name", "Plan", "Actual", "Status"],
              ["2026-12-01", "L1", "Asha", "2026-12-02", "", ""]]
    s = read(values)["stages"][0]
    lay = fms_layout.detect(values)["stages"][0]
    assert s["who"] == "Master" and s["who_column"] == ("Master Name" if lay["doer_col"] is not None else "")


CHECKLIST = [["Name", "Email", "Department", "Task ID", "Freq", "Task", "Planned", "Actual", "Status"],
             ["Asha", "a@example.com", "HR", "T1", "D", "Open the office", "2026-12-01", "2026-12-01", "Done"],
             ["Asha", "a@example.com", "HR", "T1", "D", "Open the office", "2026-12-02", "", ""],
             ["Ramesh", "r@example.com", "HR", "T2", "W", "Check the  fire exits", "2026-12-02", "", ""],
             ["", "", "HR", "T3", "", "Water the plants", "2026-12-02", "", ""]]


def test_a_checklist_is_its_tasks():
    m = read(CHECKLIST)
    assert m["tasks"] == {"total": 3, "rows": [{"task": "Open the office", "who": "Asha", "often": "Daily"},
                                               {"task": "Check the fire exits", "who": "Ramesh", "often": "Weekly"},
                                               {"task": "Water the plants", "who": "", "often": ""}]}
    assert read(BOOK)["tasks"] is None


def test_a_task_with_a_new_number_every_day_is_one_task():
    values = [CHECKLIST[0], *([*CHECKLIST[1][:3], f"T{n}", *CHECKLIST[1][4:]] for n in range(5))]
    assert read(values)["tasks"]["total"] == 1


def test_a_number_or_a_link_is_not_an_answer():
    values = [["What", "Entry", "", "Check it"], ["How", 886478, "", 12], ["When", "", "", "Form: https://example.com/x"],
              ["Date", "Lot No", "", "Plan", "Actual", "Status"], ["2026-12-01", "L1", "", "2026-12-02", "", ""]]
    m = read(values)
    assert m["lines"]["how"] == "" and (m["stages"][0]["how"], m["stages"][0]["when"]) == ("", "")


def test_rules_may_call_the_next_stage_anything():
    assert fms_skill.read_rules(RULES) == [{"stage": "S1", "status": "Done", "next": "2"}, {"stage": "S1", "status": "PAYMENT ISSUE", "next": "CLOSED"},
                                           {"stage": "S2", "status": "GR", "next": "3"}]


def test_the_text_of_a_tab_in_plain_words():
    assert fms_method.notes([["Process - part payment"], [], ["", "Call the party", "Then the master"], [45464.0], ["x" * 500]]) == [
        "Process - part payment", "Call the party · Then the master", "x" * 297 + "…"]
    assert fms_method.NOTES.match("RULES") and fms_method.NOTES.match("How to use") and fms_method.NOTES.match("HOW ") and not fms_method.NOTES.match("However")


# ---- where the Plan dates come from ----------------------------------------------------------------

def plans(*formulas, values=BOOK):
    """The two stages' Plan formulas in the first data row (row 7)."""
    row = [""] * 13
    row[3], row[8] = formulas
    lay = fms_layout.detect(values)
    return fms_method.plans([values[5], row], values, lay)


def test_a_plan_from_the_stage_before_with_its_days_and_sundays_off():
    one, two = plans('=IF(A7="","",DATE(YEAR(A7),MONTH(A7),5))', '=IF(N(G7)=2,WORKDAY.INTL(E7,$I$5,"0000001"),"")')
    assert one == {"typed": False, "from": ["Date"], "days": None, "off": ""}
    assert two == {"typed": False, "from": ["S1 Next Stage", "S1 Actual"], "days": 15, "off": "Sundays"}


def test_days_written_into_the_formula_itself():
    _, two = plans("", '=if(F7="Done", E7+7, "Not Required 9")')
    assert two["days"] == 7 and two["from"] == ["S1 Status", "S1 Actual"] and two["off"] == ""


def test_two_different_numbers_of_days_say_none():
    assert plans("", "=IF(F7=1,E7+7,E7+2)")[1]["days"] is None


def test_a_plan_without_a_formula_is_typed_by_hand_and_a_formula_in_the_heading_fills_the_column():
    one, two = plans("46000", "")
    assert one["typed"] is True and two is None  # nothing there: not known
    lay = fms_layout.detect(BOOK)
    head = [*BOOK[5]]
    head[8] = '={"Plan";ARRAYFORMULA(IF(E7:E<>"",E7:E+3,""))}'
    assert fms_method.plans([head, [""] * 13], BOOK, lay)[1] == {"typed": False, "from": ["S1 Actual"], "days": 3, "off": ""}


def test_a_plan_from_another_tab_names_it():
    assert plans("=IFERROR(VLOOKUP(B7,'Daily Outward'!A:C,3,0),\"\")", "=I7")[0]["from"] == ["Lot No", "tab Daily Outward"]


def test_adding_hours_is_not_days():
    assert plans("", "=if(E7=\"\",\"\",E7+(1/24))")[1]["days"] is None


def test_a_heading_with_its_own_stage_number_is_not_numbered_twice():
    values = [["Date", "Lot No", "", "S1_Planned", "S1_Actual", "S1_Status", "S1_Next", "", "S2_Planned", "S2_Actual"], ["2026-12-01", "L1", "", "2026-12-02"]]
    lay = fms_layout.detect(values)
    assert fms_method.plans([values[0], [""] * 8 + ["=IF(G2=2,E2+1,\"\")"]], values, lay)[1]["from"] == ["S1 Next", "S1 Actual"]


# ---- all of it for the screen --------------------------------------------------------------------------

def page(values=BOOK, extra=None, now=None, **sheet):
    lay = fms_layout.detect(values, title="FMS")
    return fms_method.page([{"tab": "FMS", **fms_method.read(values, lay)}], extra, now or {}, {"check_status": 0, "duplicate": 0, "unparsed": 0, **sheet})


EXTRA = {"rules": fms_skill.read_rules(RULES), "notes": [], "plans": {"FMS": [{"typed": False, "from": ["Date"], "days": None, "off": ""},
                                                                              {"typed": False, "from": ["S1 Actual"], "days": 15, "off": "Sundays"}]}}


def test_every_status_says_where_it_leads():
    one, two = page(extra=EXTRA)["parts"][0]["stages"]
    assert one["words"] == [{"text": "Done", "n": 2, "next": "2", "closed": False}, {"text": "PAYMENT ISSUE", "n": 1, "next": "", "closed": True}]
    assert two["words"] == [{"text": "GR", "n": 0, "next": "3", "closed": False}]  # in the rules, not used yet
    assert two["plan"]["off"] == "Sundays"


def test_a_status_without_a_rule_is_marked_only_where_there_are_rules():
    rules = [r for r in EXTRA["rules"] if r["status"] != "Done"]
    assert page(extra={**EXTRA, "rules": rules})["parts"][0]["stages"][0]["words"][0] == {"text": "Done", "n": 2, "next": None, "closed": False}
    assert "next" not in page(extra={**EXTRA, "rules": []})["parts"][0]["stages"][0]["words"][0]


def test_the_numbers_of_now_stand_at_their_stage():
    name = fms_layout.detect(BOOK)["stages"][1]["name"]
    now = {"stages": {("FMS", name): {"open": 2, "late": 1, "longest": 4, "doers": ["Master"]}}, "items": {"FMS": {"all": 4, "running": 2}}}
    p = page(extra=EXTRA, now=now)["parts"][0]
    assert [(s["open"], s["late"], s["longest"], s["doers"]) for s in p["stages"]] == [(0, 0, 0, []), (2, 1, 4, ["Master"])]
    assert p["items"] == {"all": 4, "running": 2}


def checks(**kw):
    return {c["key"]: (c["ok"], c["why"]) for c in page(**kw)["checks"]}


def test_a_sheet_made_as_the_playbook_says_passes_all():
    book = [[*r] for r in BOOK]
    book[4][3], book[6][10] = 1, "GR"
    out = checks(values=book, extra=EXTRA)
    assert all(ok for ok, _ in out.values()) and list(out) == ["top", "doer", "time", "plan", "status", "rules", "final", "clean"]


def test_what_a_sheet_lacks_is_named():
    book = [[*r] for r in BOOK[1:]]
    book[1] = ["", "", "", "Asha"]                                    # no Who row
    book[2] = ["How"]
    book[3] = ["When", "", "", "", "", "", "", "", 3]
    book[4] = ["Remarks" if c == "Status" and i > 6 else "Remark" if c == "FINAL STATUS" else c for i, c in enumerate(book[4])]
    extra = {"rules": [], "notes": [{"tab": "Rules", "lines": ["x"]}], "plans": {"FMS": [{"typed": True, "from": [], "days": None, "off": ""},
                                                                                        {"typed": False, "from": ["S1 Actual"], "days": 7, "off": ""}]}}
    out = checks(values=book, extra=extra, check_status=2, duplicate=1, unparsed=0)
    assert out["top"] == (False, "Not filled in: Who, How.")
    assert out["doer"][0] is False and "2" in out["doer"][1]
    assert out["time"] == (False, "No time for stage 1. Stage 2: the When row says 3 days, the Plan formula adds 7.")
    assert out["plan"] == (False, "Typed by hand in stage 1.")
    assert out["status"] == (False, "No Status column in stage 2.")
    assert out["rules"] == (False, "Its Rules tab is plain text, so no formula can use it.")
    assert out["final"] == (False, "There is no Final Status column.")
    assert out["clean"] == (False, "2 cells say CHECK STATUS: the status they have is not in the Rules tab. 1 row is marked as a duplicate.")


def test_days_counted_from_the_entry_date_are_not_compared_with_the_stage_s_own():
    """"When: 15" after the stage before, and "Date + 7" from the start, are two different counts."""
    plan = {"typed": False, "from": ["Date", "S1 Status"], "days": 7, "off": ""}
    assert checks(values=[[*r] for r in BOOK], extra={**EXTRA, "plans": {"FMS": [None, plan]}})["time"][0] is True
    assert checks(values=[[*r] for r in BOOK], extra={**EXTRA, "plans": {"FMS": [None, {**plan, "from": ["S1 Plan"]}]}})["time"][0] is False


def test_the_sheet_s_own_word_for_a_missing_rule_is_used():
    book = [*BOOK[:6], *([*r[:2], "Check", *r[3:]] for r in BOOK[6:])]
    assert checks(values=book, extra=EXTRA)["clean"] == (False, "4 cells say Check: the status they have is not in the Rules tab.")


def test_what_was_not_looked_at_is_not_called_missing():
    out = checks(extra=None)
    assert out["plan"][0] is None and out["rules"][0] is None


def test_a_checklist_is_checked_as_a_checklist():
    out = checks(values=CHECKLIST)
    assert out == {"doer": (False, "1 of 3 tasks has no name."), "often": (False, "1 of 3 tasks does not say how often."), "clean": (True, "")}
    p = page(values=CHECKLIST)["parts"][0]
    assert p["stages"] == [] and p["tasks"]["total"] == 3 and p["items"] is None


