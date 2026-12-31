"""The employee list in the app: who each doer is, one score per person, and what is left to a person (needs Postgres; sample people)."""
import asyncio
import io
import json
from datetime import date, datetime

import openpyxl
import pytest
from conftest import give_access
from test_fms_follow_up import ADMIN, EDITOR, H, STAFF, VIEWER, ok

from app import access, db, departments as dp, fms_chat, fms_dashboard, fms_doers, fms_layout, fms_lock, fms_people, fms_remind, store

pytestmark = pytest.mark.db

TODAY = date(2026, 12, 7)  # Monday; last full week = 30 Nov - 6 Dec
HEAD = ["CODE", "FullName", "Division", "SubDepartment", "Designation", "BirthDate", "Mobile1", "Mobile2", "Joining Date"]
LIST = [[1, "RAMESH MOHAN SHAH", "STAFF", "ACCOUNT", "ACCOUNTANT", "01/02/1990", "9000000001", None, None],
        [2, "ASHA MOHAN DESAI", "STAFF", "ACCOUNT", "ASSISTANT", None, None, None, None],
        [3, "MEENA RAVI JOSHI", "MANAGEMENT", "MANAGEMENT", "DIRECTOR", None, None, None, None],
        ["4-A", "VIJAY RAM", "STAFF", "STORE", "KEEPER", None, None, None, None]]


def grid(*jobs):
    """One stage; (doer, planned day of December, done day or None) per row."""
    return [["Sample FMS"], ["", "", "S1 - Check"], ["Lot", "Doer", "Plan", "Actual"],
            *([f"L{i}", who, f"{d:02d}/12/2026", f"{a:02d}/12/2026" if a else ""] for i, (who, d, a) in enumerate(jobs))]


def excel(rows=LIST):
    book, out = openpyxl.Workbook(), io.BytesIO()
    for r in [HEAD, *rows]:
        book.active.append(r)
    book.save(out)
    return out.getvalue()


@pytest.fixture
def api(client, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", ADMIN)

    def clear():
        for t in ("dept_systems", "departments", "dept_locked_scores", "dept_doers", "dept_heads", "dept_reminders", "dept_reports", "fms_employees"):
            db.execute(f"DELETE FROM {t}")
        db.execute("DELETE FROM settings WHERE key=%s", (fms_people.LIST_KEY,))
        for t in ("dept_stage_jobs", "dept_weekly_scores"):
            db.execute(f"DELETE FROM warehouse.{t}")
    clear()
    client.grids = {"SA": grid(("Ramesh Bhai", 1, 1), ("Ramesh Bhai", 2, 2), ("RAMESH SHAH", 3, None), ("Asha", 2, 3), ("Meena Sir", 2, None), ("HOD", 1, None)),
                    "SB": grid(("Vijay", 1, 1), ("Meena Madam", 2, 2), ("Asha / Vijay", 1, None), ("Zubin", 1, None))}

    async def reader(system):
        return [list(r) for r in client.grids[system["spreadsheet_id"]]]

    async def no_tabs(system):
        return []
    monkeypatch.setattr(dp, "READER", reader)
    monkeypatch.setattr(dp, "TABS", no_tabs)
    monkeypatch.setattr(dp, "_now", lambda: datetime(2026, 12, 7, 11, 0))
    monkeypatch.setattr(dp, "_today", lambda: TODAY)
    client.acc, client.store = dp.add_department("Account")["id"], dp.add_department("Store")["id"]
    client.sid = {}
    for dept, sid, name in ((client.acc, "SA", "Bill FMS"), (client.store, "SB", "Spare FMS")):
        client.sid[sid] = dp.add_system(dept, name=name, kind="fms", source="shared", spreadsheet_id=sid, tab="",
                                        layout=fms_layout.detect(client.grids[sid]), added_by=ADMIN)["id"]
    asyncio.run(dp.refresh_all())
    give_access([EDITOR], {"fms": "edit"}, [client.acc])
    give_access([VIEWER], {"fms": "view"}, ["*"])
    give_access([STAFF], {"chat": "view"}, [])
    yield client
    clear()
    db.execute("DELETE FROM accounts WHERE email=%s", (VIEWER,))
    give_access()


def upload(api, rows=LIST, who=ADMIN, name="master.xlsx", data=None):
    return api.post("/api/fms/employees", headers=H(who), files={"file": (name, data or excel(rows))})


def people(api, who=ADMIN):
    return ok(api.get("/api/fms/people", headers=H(who)))


def pick(api, *doers, who=ADMIN, **what):
    return api.post("/api/fms/people", headers=H(who), json={"doers": [{"department_id": d, "doer": n} for d, n in doers], **what})


def scores(dept):
    """{doer: (planned, done, late, score)} of the week 30 Nov - 6 Dec."""
    return {r["doer"]: (r["planned"], r["done"], r["late"], round(r["score_pct"], 1)) for r in db.rows(
        "SELECT * FROM warehouse.dept_weekly_scores WHERE department_id=%s AND doer<>'' AND week_start='2026-11-30'", (dept,))}


def doer(api, dept, name):
    listed = next(d for d in ok(api.get("/api/fms/doers", headers=H(ADMIN)))["departments"] if d["id"] == dept)["doers"]
    return next(x for x in listed if x["doer"] == name)


# ---- the list ------------------------------------------------------------------------------------

def test_the_list_is_read_and_kept(api):
    assert people(api)["list"] is None
    out = ok(upload(api, [*LIST, [1, "SOMEONE"], ["", "NOBODY"]]))
    assert out["employees"] == 4 and [p["line"] for p in out["problems"]] == [6, 7]
    now = people(api)["list"]
    assert (now["count"], now["by"], now["file"]) == (4, ADMIN, "master.xlsx")
    assert db.rows("SELECT * FROM fms_employees WHERE code='1'")[0] == {
        "code": "1", "name": "RAMESH MOHAN SHAH", "team": "ACCOUNT", "division": "STAFF", "designation": "ACCOUNTANT", "phone": "919000000001", "position": 0}
    bad = upload(api, data=b"x")
    assert bad.status_code == 400 and people(api)["list"]["count"] == 4  # a bad file takes nothing away


def test_who_may_add_and_see_the_list(api):
    assert upload(api, who=EDITOR).status_code == 403  # it is about all departments
    assert upload(api, who=VIEWER).status_code == 403
    ok(upload(api))
    for path in ("/api/fms/people", "/api/fms/employees?q=asha"):
        assert api.get(path, headers=H(VIEWER)).status_code == 403
        assert api.get(path, headers=H(EDITOR)).status_code == 200
    assert "fms_employees" in db.APP_TABLES  # numbers of people: closed to the AI's SQL


def test_employees_are_found_by_code_and_name(api):
    ok(upload(api))
    find = lambda q: [e["code"] for e in ok(api.get("/api/fms/employees", params={"q": q}, headers=H(ADMIN)))["employees"]]  # noqa: E731
    assert find("4-a") == ["4-A"] and find("shah ram") == ["1"] and find("  ") == [] and find("zz") == []
    assert set(ok(api.get("/api/fms/employees?q=asha", headers=H(ADMIN)))["employees"][0]) == {"code", "name", "team", "designation"}


# ---- one person, one score -----------------------------------------------------------------------

def test_every_way_to_write_a_person_is_one_score(api):
    assert scores(api.acc)["RAMESH SHAH"] == (1, 0, 0, -100.0)
    ok(upload(api))
    now = scores(api.acc)
    assert now["Ramesh Bhai"] == (3, 2, 0, -33.3) and "RAMESH SHAH" not in now
    assert now["Asha"] == (1, 1, 1, -50.0) and "Meena Sir" in now and "HOD" in now
    row = doer(api, api.acc, "Ramesh Bhai")
    assert (row["emp_id"], row["employee"], row["also"]) == ("1", {"code": "1", "name": "RAMESH MOHAN SHAH", "team": "ACCOUNT", "designation": "ACCOUNTANT"},
                                                             ["RAMESH SHAH"])
    assert (row["phone"], row["late_now"], row["sure"]) == ("919000000001", 1, True)


def test_the_name_stays_joined_when_the_sheet_is_read_again(api):
    ok(upload(api))
    api.grids["SA"].append(["L9", "ramesh ji", "04/12/2026", ""])
    asyncio.run(dp.refresh_system(api.sid["SA"]))
    assert scores(api.acc)["Ramesh Bhai"] == (4, 2, 0, -50.0) and "ramesh ji" not in scores(api.acc)
    before = db.rows("SELECT xmin::text AS x FROM warehouse.dept_stage_jobs ORDER BY 1")
    asyncio.run(dp.refresh_all())
    assert db.rows("SELECT xmin::text AS x FROM warehouse.dept_stage_jobs ORDER BY 1") == before  # nothing new: nothing written


def test_the_same_name_is_one_doer_also_without_a_list(api):
    api.grids["SA"] += [["L9", "MEENA MADAM", "04/12/2026", ""], ["L10", "Meena / Asha", "04/12/2026", ""]]
    asyncio.run(dp.refresh_all())
    assert scores(api.acc)["MEENA MADAM"][0] == 2 and scores(api.acc)["Meena / Asha"][0] == 1
    assert doer(api, api.acc, "MEENA MADAM")["also"] == ["Meena Sir"]


def test_any_way_to_write_the_name_finds_the_person(api):
    ok(upload(api))
    for name in ("RAMESH SHAH", "ramesh bhai", "Ramesh", "1", "Ramesh Mohan Shah"):
        assert len(dp.jobs(api.acc, doer=name)) == 3, name
        assert dp.period_scores([api.acc], 1, doer=name)["score"]["planned"] == 3, name
        assert fms_dashboard.Scope(api.acc, doer=name).doer == "Ramesh Bhai", name
        assert len(dp.jobs_in_range(api.acc, date(2026, 12, 1), date(2026, 12, 31), doer=name)) == 3, name
    assert dp.jobs(api.acc, doer="Nobody") == []
    out = fms_chat.fms_scores({"department": "Account", "doer": "1"})
    assert out["doer"] == "Ramesh Bhai" and out["employee"]["designation"] == "ACCOUNTANT" and out["score"]["planned"] == 3


def test_a_locked_week_is_one_score_too(api):
    assert fms_lock.locked(date(2026, 11, 30))  # locked by the first read, before the names were joined
    ok(upload(api))
    r = fms_lock.locked(date(2026, 11, 30))[api.acc, "", "ramesh bhai"]
    assert (r["planned"], r["done"], r["done_on_time"], r["pending"], round(r["score_pct"], 1)) == (3, 2, 2, 1, -33.3)
    week = dp.department_detail(api.acc, "2026-11-30")["doers"]
    assert [d["doer"] for d in week if "RAMESH" in d["doer"].upper()] == ["Ramesh Bhai"]


def test_reminders_and_my_score_are_about_the_whole_person(api):
    ok(api.put("/api/fms/doers", headers=H(ADMIN), json={"department_id": api.acc, "doer": "RAMESH SHAH", "phone": "", "email": STAFF}))
    ok(upload(api))
    mail = [m for d in fms_remind.listing()["departments"] for m in d["messages"] if m["name"] == "Ramesh Bhai"]
    assert [(m["jobs"], m["phone"]) for m in mail] == [(1, "919000000001")]
    mine = ok(api.get("/api/my-score", headers=H(STAFF)))
    assert mine["names"] == [{"doer": "Ramesh Bhai", "department": "Account"}] and mine["last_week"]["score"]["planned"] == 3
    assert mine["last_week"]["locked"]["planned"] == 3 and len(mine["late"]) == 1


# ---- what a person says --------------------------------------------------------------------------

def test_a_name_that_is_not_sure_is_asked_once_for_all_departments(api):
    ok(upload(api))
    out = people(api)
    assert (out["doers"], out["tied"]) == (8, 3)
    asked = {o["names"][0]: o for o in out["open"]}
    assert set(asked) == {"Meena Madam", "HOD", "Asha / Vijay", "Zubin"}
    meena = asked["Meena Madam"]
    assert meena["names"] == ["Meena Madam", "Meena Sir"] and meena["kind"] == "person" and [o["code"] for o in meena["options"]] == ["3"]
    assert {p["department"] for p in meena["places"]} == {"Account", "Store"} and meena["jobs"] == 2
    assert (asked["HOD"]["kind"], asked["Asha / Vijay"]["kind"], asked["Zubin"]["options"]) == ("role", "several", [])
    left = ok(pick(api, *((p["department_id"], p["doer"]) for p in meena["places"]), code="3"))
    assert left["tied"] == 5 and "Meena Madam" not in {o["names"][0] for o in left["open"]}
    assert doer(api, api.acc, "Meena Sir")["emp_id"] == "3" and doer(api, api.acc, "Meena Sir")["sure"] is False


def test_a_role_that_is_a_person_counts_for_the_person(api):
    ok(upload(api))
    ok(pick(api, (api.acc, "HOD"), code="2"))
    assert scores(api.acc)["Asha"] == (2, 1, 1, -75.0) and "HOD" not in scores(api.acc)
    ok(pick(api, (api.acc, "HOD"), code="3"))
    assert scores(api.acc)["Asha"][0] == 1 and scores(api.acc)["Meena Ravi Joshi"][0] == 1


def test_nobody_of_the_list_is_an_answer(api):
    ok(upload(api))
    ok(pick(api, (api.acc, "Ramesh Bhai"), code=""))
    ok(upload(api))
    assert doer(api, api.acc, "Ramesh Bhai")["emp_id"] == ""
    assert "Ramesh Bhai" not in {n for o in people(api)["open"] for n in o["names"]}


def test_two_people_who_were_joined_can_be_told_apart(api):
    ok(upload(api))
    ok(pick(api, (api.acc, "RAMESH SHAH"), apart=True))
    assert scores(api.acc)["Ramesh Bhai"][0] == 2 and scores(api.acc)["RAMESH SHAH"][0] == 1
    asyncio.run(dp.refresh_all())
    assert scores(api.acc)["RAMESH SHAH"][0] == 1
    assert "RAMESH SHAH" in {n for o in people(api)["open"] for n in o["names"]}  # who is it then?


def test_only_an_employee_of_the_list_can_be_picked(api):
    ok(upload(api))
    assert pick(api, (api.acc, "HOD"), code="99").status_code == 400
    assert pick(api, (api.acc, "Not there"), code="1").status_code == 400
    save = lambda code, name="HOD": api.put("/api/fms/doers", headers=H(ADMIN), json={"department_id": api.acc, "doer": name, "emp_id": code})  # noqa: E731
    assert "99" in save("99").json()["detail"]
    assert ok(save("2"))["emp_id"] == "2" and scores(api.acc)["Asha"][0] == 2
    assert ok(save("", "Asha"))["emp_id"] == "" and scores(api.acc)["Asha"][0] == 1 and "HOD" in scores(api.acc)


def test_a_newer_list_changes_what_was_matched_and_keeps_what_a_person_said(api):
    ok(upload(api))
    ok(pick(api, (api.acc, "HOD"), code="3"))
    ok(upload(api, [r for r in LIST if r[0] not in (1, 3)]))
    assert doer(api, api.acc, "Ramesh Bhai")["emp_id"] == ""
    gone = next(o for o in people(api)["open"] if o["kind"] == "gone")
    assert gone["names"] == ["HOD"] and gone["code"] == "3"


def test_an_editor_of_one_department_answers_for_it_only(api):
    ok(upload(api))
    out = people(api, EDITOR)
    assert {p["department"] for o in out["open"] for p in o["places"]} == {"Account"} and out["doers"] == 4
    assert pick(api, (api.acc, "HOD"), who=EDITOR, code="2").status_code == 200
    assert pick(api, (api.store, "Zubin"), who=EDITOR, code="2").status_code in (403, 404)
    assert pick(api, (api.acc, "HOD"), who=VIEWER, code="2").status_code == 403


def test_the_bot_can_say_who_is_not_known(api):
    ok(upload(api))
    out = fms_chat.fms_scores({"show": "names"})
    assert out["doers"] == 8 and out["tied_to_an_employee"] == 3
    assert {"HOD", "Zubin"} <= {n for o in out["not_known"] for n in o["names"]}
    token = access.CURRENT.set(access.person(EDITOR))
    try:
        assert "Zubin" not in json.dumps(fms_chat.fms_scores({"show": "names"}))
    finally:
        access.CURRENT.reset(token)


def test_a_moved_system_takes_the_answers_along(api):
    ok(upload(api))
    ok(pick(api, (api.store, "Zubin"), code="2"))
    fms_doers.copy_contacts(api.sid["SB"], api.store, api.acc)
    assert fms_doers.contacts(api.acc)["asha"]["emp_id"] == "2"
    assert store.get_setting(fms_people.LIST_KEY, None)["count"] == 4


def test_a_corrected_spelling_in_the_sheet_keeps_the_locked_week_together(api):
    ok(upload(api))
    api.grids["SA"] = [[c.replace("RAMESH SHAH", "Ramesh Bhai") for c in r] for r in api.grids["SA"]]
    asyncio.run(dp.refresh_all())
    assert scores(api.acc)["Ramesh Bhai"][0] == 3 and fms_lock.locked(date(2026, 11, 30))[api.acc, "", "ramesh bhai"]["planned"] == 3
    api.grids["SA"] = [r for r in api.grids["SA"] if "Ramesh Bhai" not in r]
    asyncio.run(dp.refresh_all())
    assert not [r for r in db.rows("SELECT doer, person, emp_id FROM dept_doers WHERE department_id=%s", (api.acc,)) if "RAMESH" in r["doer"].upper()]


def test_a_name_that_becomes_sure_through_another_department_is_scored_there_too(api):
    api.grids["SA"].append(["L9", "Vijay", "04/12/2026", ""])
    api.grids["SB"] = grid(("Zubin", 1, None))
    asyncio.run(dp.refresh_all())
    ok(upload(api))
    ok(pick(api, (api.acc, "HOD"), code="4-A"))
    assert scores(api.acc)["Vijay"][0] == 1 and scores(api.acc)["Vijay Ram"][0] == 1  # nothing says who Vijay in Account is
    api.grids["SB"].append(["L9", "Vijay", "04/12/2026", ""])
    asyncio.run(dp.refresh_system(api.sid["SB"]))
    assert [v[0] for k, v in scores(api.acc).items() if k.startswith("Vijay")] == [2]


def test_an_id_typed_with_somebody_elses_name_is_refused(api):
    ok(upload(api))
    fms_doers.check_id(api.acc, "Ramesh bhai", "1")
    for name, code, says in (("Zubin", "1", "belongs to RAMESH MOHAN SHAH"), ("Ramesh", "99", "Nobody in the employee list")):
        with pytest.raises(ValueError, match=says):
            fms_doers.check_id(api.acc, name, code)
