"""What BSM AI asks about a sheet, and what the answers change. Made-up grids and names; nothing talks to Google."""
import asyncio
import json

import pytest
from conftest import give_access
from test_fms_how import sheet  # noqa: F401 - fixture
from test_fms_master_sync import ADMIN, H, env  # noqa: F401 - env: fixture of `sheet`
from test_fms_method import BOOK, CHECKLIST, RULES

from app import access, db, departments as dp, fms_answers, fms_ask, fms_layout as fl, fms_method, fms_questions as fq, fms_skill, store, tools
from app.errors import ToolInputError

VIEWER = "viewer@bhaskarsilkmills.in"
GRID = [["", "", "", "S1 - Pack - Asha / Ramesh", "", "", "STEP 2 - Send"],
        ["Lot", "Type", "Checked by", "Plan", "Actual", "Status", "Plan", "Actual", "Status"],
        ["L1", "Export", "Meena", "2026-12-01", "2026-12-02", "Done", "2026-12-04", "", ""],
        ["L2", "Local", "Ravi", "2026-12-01", "", "", "", "", ""],
        ["L3", "local ", "", "2026-12-03", "", "", "", "", ""]]


def ask(grid=GRID, **more):
    layout = fl.detect(grid, title="FMS")
    cols = fq.columns(grid, layout)
    return layout, cols, {(q["stage"], q["topic"]): q for q in fq.questions("FMS", layout, cols, **more)}


def test_every_stage_is_asked_five_things():
    layout, cols, asked = ask()
    pack, send = (s["name"] for s in layout["stages"])
    assert [t for s, t in asked if s == pack] == ["plan", "actual", "doer", "rule", "from"]
    assert asked[pack, "plan"]["guess"] == {"col": 3} and asked[pack, "actual"]["guess"] == {"col": 4}
    assert "Asha / Ramesh" in asked[pack, "rule"]["why"] and asked[send, "rule"]["why"] == ""
    assert asked[send, "doer"]["guess"] is None and asked[send, "doer"]["why"] == "The sheet names nobody for it."
    assert cols[1] == {"col": 1, "letter": "B", "head": "Type", "few": True, "values": ["Export", "Local"]}


def test_a_checklist_is_asked_about_too():
    layout = fl.detect(CHECKLIST, title="Tasks")
    asked = fq.questions("Tasks", layout, fq.columns(CHECKLIST, layout))
    assert [q["topic"] for q in asked] == ["kind", "plan", "actual", "doer", "rule", "from"] and asked[0]["guess"] == {"choice": "checklist"}


def test_a_sheet_with_one_plan_and_actual_is_a_task_list():
    grid = [["Work", "Doer", "Plan", "Actual"], ["Call the party", "Asha", "2026-12-01", ""]]
    assert ask(grid)[2]["", "kind"]["guess"] == {"choice": "tasks"} and ask()[2]["", "kind"]["guess"] == {"choice": "fms"}


@pytest.mark.parametrize("rows, guess, why", [
    ([("5", "5")] * 6 + [("", "")] * 9, "all", ""), ([("5", "")] * 5 + [("5", "6")], "each", ""), ([("5", "5")] * 3 + [("5", "")] * 3, "each", "In 3 of 6 rows"),
    ([("5", "5")] * 2 + [("", "")] * 9, None, "Too few rows")])
def test_actual_dates_that_come_all_together_are_noticed(rows, guess, why):
    grid = [*GRID[:2], *(["L", "", "", "2026-12-01", a and f"2026-12-0{a}", "", "2026-12-04", b and f"2026-12-0{b}", ""] for a, b in rows)]
    layout, cols, _ = ask(grid)
    q = next(q for q in fq.questions("FMS", layout, cols, seen=fq.work(fl.extract(grid, layout, "X")[0])) if q["topic"] == "together")
    assert q["guess"] == (guess and {"choice": guess}) and q["why"].startswith(why) and bool(q["why"]) == bool(why)


def marked(questions, answers=()):
    asked = [{**q, "answer": "said" if (q["stage"], q["topic"]) in answers else ""} for q in questions]
    fq.mark(asked)
    return asked


def test_only_what_the_score_needs_and_the_sheet_does_not_say_is_asked():
    layout, _, asked = ask()
    send = layout["stages"][1]["name"]
    doers = [{"name": "HOD", "jobs": 9, "open": 4}, {"name": "Asha / Ramesh", "jobs": 2, "open": 0}]
    got = marked([*asked.values(), *fq.person_questions(doers, set()), fq.last_question()])
    # Two names, a role as the doer, typed Plan dates, dates that partly come together: BSM AI goes by what the sheet says.
    assert {(q["stage"], q["topic"]) for q in got if q["open"]} == {(send, "doer")}
    assert all(q["why"] for q in got if q["topic"] in ("rule", "together") and q["stage"] != send)  # said beside it, without asking
    assert not any(q["open"] for q in marked(asked.values(), {(send, "doer")}))


@pytest.mark.parametrize("cells, why", [
    (["2026-12-02", "2026-12-05"], ""), (["46358", "46360"], ""), (["ok", "2026-12-05", "done", "ok"], "Column E has no heading, and it holds no dates."),
    ([], "Column E has no heading, and it holds no dates.")])
def test_a_column_without_a_heading_is_known_by_its_dates(cells, why):
    layout, cols, _ = ask()
    cols = [{**c, "head": "", "values": cells} if c["col"] == 4 else c for c in cols]
    q = next(q for q in fq.questions("FMS", layout, cols) if q["topic"] == "actual")
    assert q["why"] == why and marked([q])[0]["open"] is bool(why)


def test_a_doer_is_counted_as_the_sheet_names_him_and_can_be_corrected():
    doers = [{"name": "HOD", "jobs": 9, "open": 4}, {"name": "Asha", "jobs": 2, "open": 0}, {"name": "asha ", "jobs": 1, "open": 1}, {"name": "Ravi", "jobs": 1, "open": 1}]
    hod, asha = fq.person_questions(doers, {"ravi"})
    assert hod["ask"] == 'Who is "HOD"? (9 jobs, 4 without an Actual date)' and "a role" in hod["why"] and hod["guess"] is None
    assert (asha["name"], asha["why"], asha["guess"]) == ("Asha", "", {"name": "Asha", "emp_id": ""}) and "3 jobs" in asha["ask"]
    # a role beside a name does not hide the person
    master, = fq.person_questions([{"name": "RAKESH MASTER_193", "jobs": 1, "open": 0}], set())
    assert master["why"] == "" and master["guess"]["name"] == "RAKESH MASTER_193"
    roles_first = [{"name": "Asha", "jobs": 9, "open": 4}, {"name": "HR Department", "jobs": 1, "open": 0}]
    assert [q["word"] for q in fq.person_questions(roles_first, set())] == ["HR Department", "Asha"]
    assert fq.say("person", fq.clean("person", {"name": "Asha"}, []), []) == "Asha"
    assert fq.say("person", fq.clean("person", {"name": "Asha", "emp_id": "E7"}, []), []) == "Asha (employee ID E7)"
    assert fq.clean("person", {"name": "Rakesh Master"}, [])["name"] == "Rakesh Master"


def test_where_the_plan_comes_from_is_said_as_the_formula_has_it():
    assert fq.plan_words({"typed": False, "from": ["S1 Actual"], "days": 2, "off": "Sundays"}, "") == "From S1 Actual + 2 days, Sundays off"
    assert fq.plan_words({"typed": True, "from": [], "days": None, "off": ""}, "3 days") == "Typed by hand"
    assert fq.plan_words(None, "3 days") == "3 days" and fq.plan_words(None, "") == ""


def test_a_status_without_a_rule_is_asked_about():
    layout = fl.detect(BOOK, title="FMS")
    rules = fms_skill.read_rules([r for r in RULES if "PAYMENT ISSUE" not in r])
    got = [q for q in fq.questions("FMS", layout, fq.columns(BOOK, layout), method=fms_method.read(BOOK, layout), rules=rules) if q["topic"] == "status"]
    assert [q["word"] for q in got] == ["PAYMENT ISSUE"]
    assert not [q for q in fq.questions("FMS", layout, fq.columns(BOOK, layout), method=fms_method.read(BOOK, layout), rules=[]) if q["topic"] == "status"]


def test_the_condition_decides_the_doer_row_by_row():
    layout, cols, asked = ask()
    pack, send = (s["name"] for s in layout["stages"])
    value = fq.clean("rule", {"rules": [{"col": 1, "is": "Local", "doer": "Ramesh"}]}, cols)
    new, changed = fq.apply("FMS", layout, cols, {asked[pack, "rule"]["key"]: value, asked[send, "doer"]["key"]: fq.clean("doer", {"col": 2}, cols),
                                                  asked[pack, "doer"]["key"]: {"name": "Asha"}})
    jobs, _ = fl.extract(GRID, new, "X")
    assert [(j.row_no, j.stage, j.doer) for j in jobs] == [(3, pack, "Asha"), (3, send, "Meena"), (4, pack, "Ramesh"), (5, pack, "Ramesh")]
    assert changed == {} and new["signature"]["2:1"] == "Type" and fl.check(GRID, new)
    assert fq.say("rule", value, cols) == 'Ramesh when B "Type" is "Local"'


def test_an_answer_follows_its_column_or_is_asked_again():
    layout, cols, asked = ask()
    pack, send = (s["name"] for s in layout["stages"])
    rule, doer, plan = (asked[k]["key"] for k in ((pack, "rule"), (send, "doer"), (send, "plan")))
    answers = {rule: fq.clean("rule", {"rules": [{"col": 1, "is": "Local", "doer": "Ramesh"}]}, cols), doer: fq.clean("doer", {"col": 2}, cols),
               plan: fq.clean("column", {"col": 6}, cols)}
    moved = [[r[0], "", *r[1:]] for r in GRID]
    moved[1][1], moved[1][3] = "Party", "Seen by"
    now = fl.detect(moved, title="FMS")
    new, changed = fq.apply("FMS", now, fq.columns(moved, now), answers)
    assert changed[rule]["rules"][0]["col"] == 2 and changed[doer] is None  # "Type" went one to the right, "Checked by" is gone
    assert changed[plan] is None  # one of two "Plan" headings: nobody can tell which
    assert [s["plan_col"] for s in new["stages"]] == [4, 7]


@pytest.mark.parametrize("kind, value", [("column", {"col": 99}), ("column", {}), ("column", {"col": True}), ("doer", {"name": " "}), ("text", {"text": ""}), ("choice", {"choice": "x"}), ("person", {"emp_id": "E7"}), ("person", {"name": "HOD"}), ("person", {"name": "Store Manager"}),
                                         ("rule", {}), ("rule", {"rules": [{"col": 1, "is": "", "doer": "A"}]}), ("rule", {"rules": ["x"]}),
                                         ("rule", {"rules": [{"col": 1, "is": "a", "doer": "A"}, {"col": 1, "is": "A", "doer": "B"}]})])
def test_an_answer_that_says_nothing_is_refused(kind, value):
    with pytest.raises(ValueError):
        fq.clean(kind, value, ask()[1])


def test_the_section_of_a_skill_is_replaced_and_the_rest_stays():
    text = fq.with_section("# My text\n\nkept", fq.SECTION + "\n\none")
    assert text == f"# My text\n\nkept\n\n{fq.SECTION}\n\none"
    assert fq.with_section(text + "\n\n## Mine\n\nalso kept", fq.SECTION + "\n\ntwo") == f"# My text\n\nkept\n\n## Mine\n\nalso kept\n\n{fq.SECTION}\n\ntwo"
    assert fq.with_section("as it was", "") == "as it was"


# ---- in the app -------------------------------------------------------------------------------------------------

def connect(env, title="FMS"):  # noqa: F811
    db.execute("DELETE FROM dept_answers")
    db.execute("DELETE FROM dept_doers")
    asyncio.run(dp.setup_system(env.sid, source="shared", spreadsheet_id="SA", tab="FMS", layout=fl.detect(env.tabs["FMS"], title=title)))


def get(env, email=ADMIN):  # noqa: F811
    return env.get(f"/api/fms/systems/{env.sid}/questions", headers=H(email))


def put(env, *answers, email=ADMIN):  # noqa: F811
    return env.put(f"/api/fms/systems/{env.sid}/answers", headers=H(email), json={"answers": [{"key": k, "value": v} for k, v in answers]})


def keys(env):  # noqa: F811
    asked = get(env).json()["questions"]
    stages = list(dict.fromkeys(q["stage"] for q in asked if q["stage"]))
    return {(stages.index(q["stage"]) if q["stage"] else q.get("word"), q["topic"]): q for q in asked}


def doers(env):  # noqa: F811
    return {(r["row_key"], r["stage"]): r["doer"] for r in db.rows("SELECT * FROM warehouse.dept_stage_jobs WHERE system_id=%s", (env.sid,))}


def skill(env):  # noqa: F811
    return store.get_skill(f"sys-{env.sid}")["content"]


@pytest.mark.db
def test_a_connected_system_has_questions_and_an_answer_changes_score_and_skill(sheet):  # noqa: F811
    assert get(sheet).json()["note"] == fms_answers.NOT_CONNECTED
    connect(sheet)
    first = get(sheet).json()
    assert first["ready"] and first["open"] == 0 and first["sure"] >= 10 and first["answered"] == 0
    assert fq.SECTION not in skill(sheet)
    q = keys(sheet)
    assert q[1, "from"]["guess_text"] == "From S1 Next Stage and S1 Actual + 15 days, Sundays off"
    assert not q[0, "rule"]["open"] and not q[0, "from"]["open"]  # clear enough: what BSM AI took is still there to correct
    got = put(sheet, (q[0, "rule"]["key"], {"rules": [{"col": 1, "is": "L2", "doer": "Ramesh"}]}), (q[0, "from"]["key"], {"text": "Order date + 1 day"}))
    assert got.status_code == 200 and got.json()["refresh"]["ok"] and (got.json()["open"], got.json()["answered"]) == (first["open"], 2)
    names = doers(sheet)
    assert {lot: d for (lot, _), d in names.items() if d != "Master"} == {"L1": "Asha", "L2": "Ramesh", "L3": "Asha", "L4": "Asha"}
    assert 'Ramesh when B "Lot No" is "L2"' in skill(sheet) and "Plan date: Order date + 1 day" in skill(sheet)
    row = sheet.get("/api/fms/questions", headers=H(ADMIN)).json()["systems"][0]
    assert (row["system"], row["open"], row["department"], row["is"]) == ("Order FMS", 0, "Store", "FMS, 2 stages")


@pytest.mark.db
def test_a_stage_that_names_nobody_is_the_question_and_its_answer_ends_it(sheet):  # noqa: F811
    sheet.tabs["FMS"] = [["" if c == "Asha" else c for c in r] for r in sheet.tabs["FMS"]]
    connect(sheet)
    asked = get(sheet).json()
    assert asked["open"] == 1 and [q["why"] for q in asked["questions"] if q["open"]] == ["The sheet names nobody for it."]
    assert sheet.get("/api/fms/questions", headers=H(ADMIN)).json()["open"] == 1
    got = put(sheet, (keys(sheet)[0, "doer"]["key"], {"name": "Asha"})).json()
    assert (got["open"], got["answered"]) == (0, 1) and "Asha" in doers(sheet).values()


@pytest.mark.db
def test_what_a_sheet_is_is_told_in_words_and_a_person_can_correct_it(sheet):  # noqa: F811
    sheet.tabs["FMS"] = CHECKLIST
    connect(sheet, title="FMS")
    told = lambda: sheet.get("/api/fms/questions", headers=H(ADMIN)).json()["systems"][0]["is"]  # noqa: E731
    assert told() == "Checklist"
    put(sheet, (keys(sheet)[None, "kind"]["key"], {"choice": "tasks"}))
    assert told() == "Task list"


@pytest.mark.db
def test_answers_survive_a_new_read_and_a_new_setup(sheet):  # noqa: F811
    connect(sheet)
    q = keys(sheet)
    put(sheet, (q[1, "doer"]["key"], {"name": "Meena"}))
    asyncio.run(dp.refresh_system(sheet.sid))
    assert "Meena" in doers(sheet).values()
    asyncio.run(dp.setup_system(sheet.sid, source="shared", spreadsheet_id="SA", tab="FMS", layout=fl.detect(BOOK, title="FMS")))
    assert "Meena" in doers(sheet).values() and "Master" not in doers(sheet).values() and "- Doer: Meena" in skill(sheet)


@pytest.mark.db
def test_a_newer_reader_keeps_what_people_said(sheet, monkeypatch):  # noqa: F811
    connect(sheet)
    put(sheet, (keys(sheet)[1, "doer"]["key"], {"name": "Meena"}))

    async def heads(system, tabs, raw=False):
        return {t: [list(r) for r in sheet.tabs[t]] for t in tabs}
    monkeypatch.setattr(dp, "HEADS", heads)
    monkeypatch.setattr(fl, "READER", fl.READER + 1)
    assert asyncio.run(dp.refresh_system(sheet.sid))["ok"]
    assert json.loads(dp._system(sheet.sid)["layout"])["reader"] == fl.READER and "Meena" in doers(sheet).values()


@pytest.mark.db
def test_an_edited_skill_gets_only_the_answers(sheet):  # noqa: F811
    connect(sheet)
    db.execute("UPDATE skills SET content='mera likha', edited=1 WHERE id=%s", (f"sys-{sheet.sid}",))
    put(sheet, (keys(sheet)[0, "from"]["key"], {"text": "Order date"}))
    assert skill(sheet).startswith("mera likha\n\n" + fq.SECTION)


@pytest.mark.db
def test_wrong_answers_save_nothing(sheet):  # noqa: F811
    connect(sheet)
    q = keys(sheet)
    twice = put(sheet, (q[0, "from"]["key"], {"text": "x"}), (q[0, "plan"]["key"], q[1, "plan"]["guess"]))
    assert twice.status_code == 400 and "twice" in twice.json()["detail"]
    assert put(sheet, ("nothing", {"text": "x"})).status_code == 400
    assert get(sheet).json()["answered"] == 0


@pytest.mark.db
def test_only_people_with_fms_edit_of_that_department_answer(sheet):  # noqa: F811
    connect(sheet)
    one = keys(sheet)[0, "from"]["key"]
    give_access([VIEWER], {"fms": "view", "chat": "view"}, [sheet.dept])
    assert get(sheet, VIEWER).status_code == 200 and put(sheet, (one, {"text": "x"}), email=VIEWER).status_code == 403
    give_access([VIEWER], {"fms": "edit", "chat": "view"}, [dp.add_department("Other")["id"]])
    assert get(sheet, VIEWER).status_code == 404 and put(sheet, (one, {"text": "x"}), email=VIEWER).status_code == 404
    assert sheet.get("/api/fms/questions", headers=H(VIEWER)).json()["systems"] == []


@pytest.mark.db
def test_a_role_becomes_a_person_and_an_id_is_asked_once(sheet):  # noqa: F811
    connect(sheet)
    q = keys(sheet)
    assert "a role" in q["Master", "person"]["why"]
    got = put(sheet, (q["Master", "person"]["key"], {"name": "Ramesh", "emp_id": "E12"}))
    assert got.status_code == 200 and {"Ramesh", "Asha"} == set(doers(sheet).values()) and 'Doer "Master" is: Ramesh (employee ID E12)' in skill(sheet)
    asyncio.run(dp.refresh_system(sheet.sid))
    assert "Ramesh" in doers(sheet).values() and keys(sheet)["Master", "person"]["answer"]
    ask_asha = keys(sheet)["Asha", "person"]["key"]
    assert "belongs to Ramesh" in put(sheet, (ask_asha, {"name": "Asha", "emp_id": "e12"})).json()["detail"]
    assert "already has" in put(sheet, (ask_asha, {"name": "Ramesh", "emp_id": "E13"})).json()["detail"]
    row = {"department_id": sheet.dept, "doer": "Asha", "phone": "", "email": ""}
    assert sheet.put("/api/fms/doers", headers=H(ADMIN), json={**row, "emp_id": "E7"}).json()["emp_id"] == "E7"
    assert ("Asha", "person") not in keys(sheet)  # known from the Doers tab
    assert sheet.put("/api/fms/doers", headers=H(ADMIN), json=row).json()["emp_id"] == "E7"  # an old page does not wipe it


@pytest.mark.db
def test_a_role_is_cleared_up_with_a_name_alone(sheet):  # noqa: F811
    connect(sheet)
    fms_answers.fms_doers.save_id(sheet.dept, "Ramesh", "E12", ADMIN)
    got = put(sheet, (keys(sheet)["Master", "person"]["key"], {"name": "Ramesh"}))
    assert got.status_code == 200 and got.json()["answered"] == 1 and "Ramesh" in doers(sheet).values()
    assert fms_answers.fms_doers.contacts(sheet.dept)["ramesh"]["emp_id"] == "E12"  # not wiped, and no quarrel about it
    two = put(sheet, (keys(sheet)["Master", "person"]["key"], {"name": "Meena"}), (keys(sheet)["Asha", "person"]["key"], {"name": "Meena", "emp_id": "E9"}))
    assert two.status_code == 200 and fms_answers.fms_doers.contacts(sheet.dept)["meena"]["emp_id"] == "E9"


@pytest.mark.db
def test_two_names_count_as_they_stand_until_a_person_says_who_does_it_when(sheet):  # noqa: F811
    sheet.tabs["FMS"] = [[c.replace("Asha", "Asha / Ramesh") if isinstance(c, str) else c for c in r] for r in sheet.tabs["FMS"]]
    connect(sheet)
    q = keys(sheet)
    assert get(sheet).json()["open"] == 0 and "Asha / Ramesh" in doers(sheet).values()
    put(sheet, (q[0, "doer"]["key"], {"name": "Asha"}), (q[0, "rule"]["key"], {"rules": [{"col": 1, "is": "L2", "doer": "Ramesh"}]}))
    assert {"Asha", "Ramesh"} < set(doers(sheet).values()) and "Asha / Ramesh" not in doers(sheet).values()


@pytest.mark.db
def test_a_removed_system_leaves_no_answers(sheet):  # noqa: F811
    connect(sheet)
    put(sheet, (keys(sheet)[0, "from"]["key"], {"text": "x"}))
    dp.remove_system(sheet.sid)
    assert db.rows("SELECT * FROM dept_answers") == []


@pytest.mark.db
def test_the_chat_asks_and_saves_after_a_card(sheet):  # noqa: F811
    sheet.tabs["FMS"] = [["" if c == "Asha" else c for c in r] for r in sheet.tabs["FMS"]]
    connect(sheet)
    tool = tools.FMS_TOOLS["fms_answer"]
    assert tool.needs_approval and tool.auto is None and tools.module_for(tool) == ("fms", access.EDIT)
    assert fms_ask.fms_questions({})["systems"][0]["system"] == "Order FMS"
    got = fms_ask.fms_questions({"system": "Order FMS"})
    assert got["open"] == 1 and [q["ask"] for q in got["questions"]] == ["Who does this stage?", "What else should BSM AI know about this system?"]
    sure = fms_ask.fms_questions({"system": "Order FMS", "show": "sure"})
    assert sum(1 for q in sure["questions"] if q.get("guess")) == sure["sure"] == got["sure"] and sure["more"] == 0
    assert next(q for q in sure["questions"] if "Master" in q["ask"])["answer_with"] == "person"
    stage = next(q["stage"] for q in sure["questions"] if q.get("stage"))
    assert {q["stage"] for q in fms_ask.fms_questions({"system": "Order FMS", "show": "sure", "about": stage.upper()})["questions"]} == {stage}
    assert "person" in [q["answer_with"] for q in fms_ask.fms_questions({"system": "Order FMS", "show": "sure", "about": "master"})["questions"]]
    who = [got["questions"][0]["id"], next(q["id"] for q in sure["questions"] if q["ask"] == "Who does this stage?")]
    args = {"system": "Order FMS", "answers": [{"id": who[1], "agree": True}, {"id": who[0], "name": "Meena"}]}
    assert tool.precheck(args) is None
    assert [r["after"] for r in tool.card(args)["rows"]] == ["Master", "Meena"]
    assert "column letter" in tool.precheck({"system": "Order FMS", "answers": [{"id": who[0], "column": "?"}]})
    assert asyncio.run(tool.call(args)) == {"system": "Order FMS", "saved": 2, "open": 0, "score_counted_again": True}
    assert [a["answer"] for a in fms_ask.fms_questions({"system": "Order FMS", "show": "answered"})["answers"]] == ["Meena", "Master"]
    with pytest.raises(ToolInputError):
        fms_ask._wanted({"system": "Order FMS", "answers": [{"id": "x"}]})


@pytest.mark.db
def test_the_bot_is_told_about_the_questions(client):
    assert "fms_questions" in store.FMS_INSTRUCTIONS and "fms_answer" in store.FMS_INSTRUCTIONS
    store.execute("UPDATE bots SET instructions=%s WHERE id='fms'", (store.FMS_INSTRUCTIONS_2026_12_24_FIX,))
    store.init()
    assert store.get_bot("fms")["instructions"] == store.FMS_INSTRUCTIONS
