"""How a system works, kept from its sheet and shown on its dashboard page. Made-up sheets and names; nothing talks to Google."""
import asyncio
import json
import time
from datetime import date

import pytest
from conftest import give_access
from test_fms_dashboard import board
from test_fms_master_sync import ADMIN, H, env  # noqa: F401 - env: fixture
from test_fms_method import BOOK, CHECKLIST, RULES

from app import db, departments as dp, fms_layout, store

TODAY = date(2026, 12, 20)
VIEWER = "viewer@bhaskarsilkmills.in"
FORMULAS = [*BOOK[:6], ["", "", "", "=A7+1", "", "", "", "", '=IF(G7=2,WORKDAY.INTL(E7,$I$5,"0000001"),"")']]


@pytest.fixture
def sheet(env, monkeypatch):  # noqa: F811
    """One FMS made as the playbook says, set up through the app. `env.tabs`: its tabs; `env.calls`: what was read."""
    monkeypatch.setattr(dp, "_today", lambda: TODAY)
    env.calls = []
    env.tabs = {"FMS": BOOK, "Rules": RULES, "How to use": [["Fill in Actual and Status only"], [], ["Ask the PC when in doubt"]], "Chart": [["x"]]}

    async def tabs(system):
        env.calls.append("tabs")
        return list(env.tabs)

    async def reader(system):
        env.calls.append(system["tab"])
        return [list(r) for r in env.tabs[system["tab"]]]

    async def cells(system, wanted):
        env.calls.append("cells")
        env.wanted = wanted
        return [([list(r) for r in env.tabs["FMS"][:9]], FORMULAS) for _ in wanted]

    for name, fake in (("TABS", tabs), ("READER", reader), ("CELLS", cells)):
        monkeypatch.setattr(dp, name, fake)
    env.dept = dp.add_department("Store")["id"]
    env.sid = dp.add_system(env.dept, name="Order FMS", kind="link", spreadsheet_id="SA", added_by=ADMIN)["id"]
    db.execute("UPDATE dept_systems SET pc='Meena', hod='Suresh' WHERE id=%s", (env.sid,))
    yield env
    store.execute("DELETE FROM accounts WHERE email=%s", (VIEWER,))


def connect(env, tab="FMS"):
    asyncio.run(dp.setup_system(env.sid, source="shared", spreadsheet_id="SA", tab=tab, layout=fms_layout.detect(env.tabs[tab], title=tab)))


def how(env, **more):
    return board(env, system=env.sid, **more)["how"]


@pytest.mark.db
def test_a_system_page_says_what_who_how_and_where_everything_stands(sheet):
    connect(sheet)
    h = how(sheet)
    assert h["people"] == {"pc": "Meena", "hod": "Suresh", "owner": ""}
    p = h["parts"][0]
    assert p["lines"]["what"] == "Orders of the day" and p["lines"]["who"] == "PC" and p["row"] == ["Lot No"]
    one, two = p["stages"]
    assert (one["who"], one["how"], one["when"], one["fill"]["actual"]) == ("Asha", "By phone", "5th of month", "E")
    assert one["words"][0] == {"text": "Done", "n": 2, "next": "2", "closed": False} and one["words"][1]["closed"] is True
    assert two["plan"] == {"typed": False, "from": ["S1 Next Stage", "S1 Actual"], "days": 15, "off": "Sundays"}
    # 2 items wait for the master, planned 17 and 18 December; L4 still at the first stage
    assert (one["open"], one["late"], one["longest"]) == (1, 1, 18) and (two["open"], two["late"], two["longest"]) == (2, 2, 3)
    assert two["doers"] == ["Master"] and p["items"] == {"all": 4, "running": 3}
    assert h["notes"] == [{"tab": "How to use", "lines": ["Fill in Actual and Status only", "Ask the PC when in doubt"]}]
    assert {c["key"]: c["ok"] for c in h["checks"]} == {"top": True, "doer": True, "time": True, "plan": True, "status": True, "rules": True, "final": True, "clean": True}


@pytest.mark.db
def test_only_a_system_s_own_page_has_it(sheet):
    connect(sheet)
    assert board(sheet)["how"] is None and board(sheet, department=sheet.dept, doer="Asha")["how"] is None
    rows = board(sheet, department=sheet.dept)["tables"]["systems"]
    assert [r["about"] for r in rows] == ["Orders of the day"]


@pytest.mark.db
def test_a_doer_s_stages_say_how_and_by_when(sheet):
    connect(sheet)
    rows = board(sheet, department=sheet.dept, doer="Asha", weeks=4)["tables"]["stages"]
    assert [(r["how"], r["when"]) for r in rows] == [("By phone", "5th of month")]


@pytest.mark.db
def test_a_system_that_was_not_read_says_so(sheet):
    h = how(sheet)
    assert h == {"people": {"pc": "Meena", "hod": "Suresh", "owner": ""}, "parts": [], "notes": [], "checks": [], "looked": False}


@pytest.mark.db
def test_the_open_jobs_of_one_stage_of_one_tab(sheet):
    connect(sheet)
    stage = how(sheet)["parts"][0]["stages"][1]["name"]
    get = lambda **q: sheet.get("/api/fms/jobs", params={"what": "open", "system": sheet.sid, **q}, headers=H(ADMIN)).json()  # noqa: E731
    assert [j["row_key"] for j in get(stage=stage, tab="FMS")] == ["L1", "L3"]
    assert len(get()) == 3 and get(stage=stage, tab="Other") == []


@pytest.mark.db
def test_reading_the_sheet_again_needs_no_other_calls_and_keeps_the_rules(sheet):
    connect(sheet)
    sheet.calls.clear()
    sheet.tabs["FMS"] = [*BOOK[:3], [*BOOK[3][:3], "By WhatsApp", *BOOK[3][4:]], *BOOK[4:]]
    asyncio.run(dp.refresh_system(sheet.sid))
    assert sheet.calls == ["FMS"]
    one = how(sheet)["parts"][0]["stages"][0]
    assert one["how"] == "By WhatsApp" and one["words"][0]["next"] == "2"


@pytest.mark.db
def test_rules_and_formulas_are_looked_at_once_a_day(sheet):
    connect(sheet)
    sheet.calls.clear()
    assert asyncio.run(dp.learn_methods()) == 0 and sheet.calls == []  # just read
    db.execute("UPDATE dept_methods SET extra_at=%s", (time.time() - 25 * 3600,))
    sheet.tabs["Rules"] = [r for r in RULES if "PAYMENT ISSUE" not in r]
    assert asyncio.run(dp.learn_methods()) == 1
    assert sheet.calls == ["tabs", "Rules", "How to use", "cells"]
    assert how(sheet)["parts"][0]["stages"][0]["words"][1] == {"text": "PAYMENT ISSUE", "n": 1, "next": None, "closed": False}
    assert "PAYMENT ISSUE →" not in store.get_skill(f"sys-{sheet.sid}")["content"]  # the chat's text says the same


@pytest.mark.db
def test_the_newest_rows_are_looked_at_for_the_formula_too(sheet):
    """Old rows are often pasted as plain dates to keep a sheet fast."""
    connect(sheet)
    db.execute("UPDATE dept_methods SET extra_at=0")
    asyncio.run(dp.learn_methods())
    assert sheet.wanted == ["'FMS'!A1:ZZ9", "'FMS'!A10:ZZ10"]


@pytest.mark.db
def test_a_system_connected_before_this_existed_is_looked_at_by_the_background_sync(sheet):
    connect(sheet)
    db.execute("DELETE FROM dept_methods")
    h = how(sheet)
    assert h["parts"] == [] and h["looked"] is False
    asyncio.run(dp.refresh_system(sheet.sid))
    assert {c["key"]: c["ok"] for c in how(sheet)["checks"]}["rules"] is None  # not looked at yet, so not called missing
    assert asyncio.run(dp.learn_methods()) == 1 and {c["key"]: c["ok"] for c in how(sheet)["checks"]}["rules"] is True


@pytest.mark.db
def test_a_few_systems_at_a_time_and_a_busy_google_stops_the_round(sheet, monkeypatch):
    connect(sheet)
    for n in range(3):
        s = dp.add_system(sheet.dept, name=f"FMS {n}", kind="fms", source="shared", spreadsheet_id=f"S{n}", tab="FMS", added_by=ADMIN,
                          layout=fms_layout.detect(BOOK, title="FMS"))
        db.execute("DELETE FROM dept_methods WHERE system_id=%s", (s["id"],))
    assert asyncio.run(dp.learn_methods(limit=2)) == 2

    async def busy(system):
        sheet.calls.append("busy")
        raise ValueError("Google API error (429): Quota exceeded")
    monkeypatch.setattr(dp, "TABS", busy)
    sheet.calls.clear()
    assert asyncio.run(dp.learn_methods()) == 0 and sheet.calls == ["busy"]
    waiting = db.rows("SELECT id FROM dept_systems s WHERE kind='fms' AND NOT EXISTS (SELECT 1 FROM dept_methods m WHERE m.system_id=s.id AND m.extra_at IS NOT NULL)")
    assert len(waiting) == 1  # it is still to be looked at


@pytest.mark.db
def test_a_sheet_that_does_not_answer_keeps_what_was_known_and_waits_a_day(sheet, monkeypatch):
    connect(sheet)
    db.execute("UPDATE dept_methods SET extra_at=0")

    async def closed(system):
        raise LookupError("no access")
    monkeypatch.setattr(dp, "TABS", closed)
    assert asyncio.run(dp.learn_methods()) == 0
    assert how(sheet)["parts"][0]["stages"][0]["words"][0]["next"] == "2"
    assert db.rows("SELECT extra_at FROM dept_methods")[0]["extra_at"] > time.time() - 60


@pytest.mark.db
def test_formulas_that_can_t_be_read_do_not_hide_the_rules(sheet, monkeypatch):
    async def no(system, wanted):
        raise LookupError("no formulas")
    monkeypatch.setattr(dp, "CELLS", no)
    connect(sheet)
    h = how(sheet)
    assert h["parts"][0]["stages"][0]["words"][0]["next"] == "2" and h["parts"][0]["stages"][0]["plan"] is None


@pytest.mark.db
def test_a_sheet_whose_words_can_t_be_understood_still_gets_its_score(sheet, monkeypatch):
    def broken(values, layout):
        raise IndexError("odd sheet")
    monkeypatch.setattr(dp.fms_method, "read", broken)
    connect(sheet)
    s = db.rows("SELECT last_error, last_read_at FROM dept_systems WHERE id=%s", (sheet.sid,))[0]
    assert s["last_error"] == "" and s["last_read_at"] and how(sheet)["parts"] == []


@pytest.mark.db
def test_a_checklist_shows_its_tasks(sheet):
    sheet.tabs = {"Master": CHECKLIST}
    connect(sheet, "Master")
    p = how(sheet)["parts"][0]
    assert p["stages"] == [] and p["items"] is None and [t["often"] for t in p["tasks"]["rows"]] == ["Daily", "Weekly", ""]
    assert "stages" in board(sheet, system=sheet.sid)["tables"]


@pytest.mark.db
def test_removing_a_system_removes_its_method(sheet):
    connect(sheet)
    dp.remove_system(sheet.sid)
    assert db.rows("SELECT * FROM dept_methods") == []


@pytest.mark.db
def test_removing_a_department_removes_the_methods_of_its_systems(sheet):
    connect(sheet)
    dp.delete_department(sheet.dept)
    assert db.rows("SELECT * FROM dept_methods") == []


@pytest.mark.db
def test_the_method_of_another_department_stays_closed(sheet):
    connect(sheet)
    other = dp.add_department("Sales")["id"]
    give_access([VIEWER], {"fms": "view"}, [other])
    r = sheet.get("/api/fms/dashboard", params={"system": sheet.sid}, headers=H(VIEWER))
    assert r.status_code in (403, 404) and "Orders of the day" not in r.text


@pytest.mark.db
def test_the_chat_s_sql_cannot_see_it(sheet):
    assert db.rows("SELECT schemaname FROM pg_tables WHERE tablename='dept_methods'") == [{"schemaname": "public"}]


def test_formulas_and_numbers_of_a_shared_sheet_come_in_one_call(monkeypatch):
    calls = []

    async def call(server, tool, args, timeout=0):
        calls.append((tool, args["ranges"]))
        return {"ranges": [{"raw": [[1]], "formulas": [["=A1"]], "values": [["1"]]}, {"raw": [], "formulas": []}]}
    monkeypatch.setattr(dp.mcp_hub, "call", call)
    out = asyncio.run(dp._cells({"spreadsheet_id": "SA", "source": "shared"}, ["'FMS'!A1:ZZ9", "'FMS'!A9:ZZ10"]))
    assert out == [([[1]], [["=A1"]]), ([], [])] and len(calls) == 1
