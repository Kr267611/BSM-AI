"""Every route is behind the access table, and the limits inside a module hold (needs Postgres)."""

import json
import re
import time
import uuid
from datetime import date, timedelta

import pytest
from conftest import give_access
from fastapi.routing import APIRoute

from app import access, access_rules, auth, departments, main, store
from app.access import Person

BOSS = "boss@bhaskarsilkmills.in"
LATE = date.today() - timedelta(days=10)  # the plan date of the sample jobs: late, and in the weeks that are scored
ON_OFF = {m for m, levels in access.MODULES.items() if levels == ("view",)}


def routes():
    return [(m, re.sub(r"\{[^}]+\}", "x1", r.path)) for r in main.app.routes
            if isinstance(r, APIRoute) and r.path.startswith("/api") for m in r.methods]


def test_every_route_has_a_rule():
    missing = [(m, p) for m, p in routes() if not auth.is_open(p, m) and not access_rules.rule_for(m, p)]
    assert missing == [], "add a rule in app/access_rules.py"
    used = {access_rules.rule_for(m, p) for m, p in routes()}
    assert set(access_rules.RULES) - used == set()


def test_unlisted_path_is_admin_only():
    assert access_rules.need_for("GET", "/api/something/new") == "admin"
    assert not access_rules.allowed(Person("a@x.in", modules={m: lv[-1] for m, lv in access.MODULES.items()}, departments=("*",)), "admin")
    assert access_rules.need_for("GET", "/api/chatter") == "admin"  # "/api/chat" does not cover it


CASES = [  # module, a read, a write
    ("drive_changes", ("GET", "/api/sheet-changes"), ("POST", "/api/drive-changes/nope/undo")),
    ("saved_reports", ("GET", "/api/exports"), ("DELETE", "/api/artifacts/nope")),
    ("skills", ("GET", "/api/skills"), ("DELETE", "/api/skills/nope")),
    ("bots", ("GET", "/api/bots"), ("DELETE", "/api/bots/nope")),
    ("memory", ("GET", "/api/memory"), ("DELETE", "/api/memory/nope")),
    ("models", ("GET", "/api/models"), ("PUT", "/api/models/nope")),
    ("reports", ("GET", "/api/reports"), ("DELETE", "/api/reports/nope")),
    ("logs", ("GET", "/api/runs"), ("POST", "/api/evals/run")),
    ("connectors", ("GET", "/api/plugins"), ("PATCH", "/api/plugins/nope")),
    ("fms", ("GET", "/api/departments"), ("PATCH", "/api/departments/nope")),
    ("usage", ("GET", "/api/usage"), None),
    ("chat", ("GET", "/api/conversations"), None),
    ("chrome", ("GET", "/api/chrome/devices"), None),
    ("computer", ("GET", "/api/pc/devices"), None),
]


@pytest.fixture
def who(client, monkeypatch):
    """who(modules, departments) -> headers of one person whose access changes."""
    monkeypatch.setenv("ADMIN_EMAILS", BOSS)
    email = f"r{uuid.uuid4().hex[:8]}@bhaskarsilkmills.in"

    def set_access(modules, departments=()):
        give_access([email], modules, departments)
        return {"authorization": "Bearer " + auth.make_token(email)[0]}

    set_access.email = email
    yield set_access
    for t, c in (("accounts", "email"), ("artifacts", "created_by")):
        store.execute(f"DELETE FROM {t} WHERE {c}=%s", (email,))


@pytest.mark.db
@pytest.mark.parametrize("module,read,write", CASES, ids=[c[0] for c in CASES])
def test_rule_table(client, who, monkeypatch, module, read, write):
    monkeypatch.setattr(main.evals, "start_suite", lambda *a: "suite")  # or 24 questions run on behind the next tests
    def status(call, headers):
        return client.request(*call, headers=headers, json={} if call[0] != "GET" else None).status_code

    nothing = who({})
    assert status(read, nothing) == 403 and (not write or status(write, nothing) == 403)
    assert client.request(*read, headers=nothing).json()["code"] == "no_access"
    view = who({module: "view"}, ["*"])
    assert status(read, view) == 200 and (not write or status(write, view) == 403)
    if write:
        edit = who({module: "edit"}, ["*"])
        assert status(read, edit) == 200 and status(write, edit) not in (401, 403)


@pytest.mark.db
def test_admin_only_routes(client, who):
    everything = who({m: lv[-1] for m, lv in access.MODULES.items()}, ["*"])
    boss = {"authorization": "Bearer " + auth.make_token(BOSS)[0]}
    for path in ("/api/outbox", "/api/warehouse"):
        assert client.get(path, headers=everything).status_code == 403
        assert client.get(path, headers=boss).status_code == 200
    assert client.patch("/api/plugins/chrome", json={"enabled": False}, headers=everything).status_code == 403


# ---- FMS for some departments ----------------------------------------------------------

@pytest.fixture
def two(client):
    """Two departments with one system, one late job and one skill each."""
    tag, out = uuid.uuid4().hex[:5], []
    for name in (f"Weaving {tag}", f"Secret {tag}"):
        d = departments.add_department(name)
        s = departments.add_system(d["id"], name=f"{name} FMS", kind="link", added_by="x", link="https://example.com")
        store.execute("INSERT INTO warehouse.dept_stage_jobs (system_id, department_id, department, system, stage, doer, row_no, plan_date) "
                      "VALUES (%s,%s,%s,%s,'S1',%s,5,%s)", (s["id"], d["id"], name, f"{name} FMS", f"Doer {name}", LATE))
        store.execute("INSERT INTO skills VALUES (%s,%s,'d','c',NULL,0,'',0,%s)", (departments.skill_id(s["id"]), name, time.time()))
        departments.recompute(d["id"])
        out.append({"dept": d["id"], "sys": s["id"], "name": name})
    yield out
    for x in out:
        try:
            departments.delete_department(x["dept"])
        except KeyError:
            pass


@pytest.mark.db
def test_fms_only_own_departments(client, who, two):
    mine, other = two
    H = who({"fms": "edit"}, [mine["dept"]])
    for path in ("/api/departments", "/api/fms", "/api/skills", f"/api/departments/{mine['dept']}", f"/api/departments/{mine['dept']}/jobs"):
        r = client.get(path, headers=H)
        assert r.status_code == 200 and mine["name"] in r.text, path
        assert other["name"] not in r.text and other["dept"] not in r.text and other["sys"] not in r.text, path
    assert client.get("/api/fms", headers=H).json()["master"] is None
    skill = {"name": "n", "description": "d", "content": "c"}
    for method, path, body in (
            ("GET", f"/api/departments/{other['dept']}", None), ("GET", f"/api/departments/{other['dept']}/jobs", None),
            ("PATCH", f"/api/departments/{other['dept']}", {"name": "x"}), ("DELETE", f"/api/departments/systems/{other['sys']}", None),
            ("POST", f"/api/departments/{other['dept']}/systems", {"name": "x", "kind": "link", "link": "https://a.b"}),
            ("POST", f"/api/fms/systems/{other['sys']}/accept", None), ("POST", f"/api/fms/systems/{other['sys']}/skill/redraft", None),
            ("PUT", f"/api/fms/systems/{other['sys']}/setup", {"spreadsheet_id": "x", "layout": {}}),
            ("GET", f"/api/fms/check/{other['sys']}/jobs?date_from=2026-01-01&date_to=2026-01-31", None),
            ("PUT", f"/api/skills/{departments.skill_id(other['sys'])}", skill), ("DELETE", f"/api/skills/{departments.skill_id(other['sys'])}", None)):
        assert client.request(method, path, json=body, headers=H).status_code == 404, (method, path)
    assert client.put(f"/api/skills/{departments.skill_id(mine['sys'])}", json=skill, headers=H).status_code == 200
    assert client.post("/api/skills", json=skill, headers=H).status_code == 403  # FMS does not open the Skills page


@pytest.mark.db
def test_fms_company_wide_needs_all_departments(client, who, two):
    calls = [("POST", "/api/departments", {"name": "x"}), ("PUT", "/api/departments/settings", {"week_start": 0, "yellow": -10, "red": -25}),
             ("POST", "/api/departments/refresh", None), ("DELETE", f"/api/departments/{two[0]['dept']}", None),
             ("POST", "/api/fms/import", {"text": "x"}), ("PUT", "/api/fms/master", {}), ("POST", "/api/fms/master/sync", None),
             ("POST", "/api/fms/connect-all", None), ("POST", "/api/fms/check", {"sheet_id": "x"})]
    H = who({"fms": "edit"}, [two[0]["dept"]])
    for method, path, body in calls:
        assert client.request(method, path, json=body, headers=H).status_code == 403, path
    assert client.delete(f"/api/departments/{two[0]['dept']}", headers=who({"fms": "edit"}, ["*"])).status_code == 200


@pytest.mark.db
def test_department_deleted_or_renamed(client, who, two):
    H = who({"fms": "view"}, [two[0]["dept"], two[1]["dept"]])
    departments.update_department(two[0]["dept"], "Renamed " + two[0]["dept"])
    departments.delete_department(two[1]["dept"])
    cards = client.get("/api/departments", headers=H).json()["departments"]
    assert [c["id"] for c in cards] == [two[0]["dept"]] and cards[0]["late_now"] == 1


# ---- limits in other modules --------------------------------------------------------------

@pytest.mark.db
def test_saved_reports_follow_their_data(client, who):
    boss = {"authorization": "Bearer " + auth.make_token(BOSS)[0]}

    def save(sql, headers=boss):
        return client.post("/api/artifacts", json={"title": "t", "columns": ["a"], "rows": [[1]], "sql": sql}, headers=headers).json()["id"]

    fms, erp, plain = save("SELECT * FROM dept_weekly_scores"), save("SELECT * FROM po_lines"), save("")
    own = save("", who({"saved_reports": "edit"}))
    try:
        def seen(H):
            ids = {a["id"] for a in client.get("/api/exports", headers=H).json()["saved"]}
            for aid in (fms, erp, plain, own):
                assert (client.get(f"/api/artifacts/{aid}/csv", headers=H).status_code == 200) == (aid in ids)
            return ids & {fms, erp, plain, own}

        assert seen(boss) == {fms, erp, plain, own}
        assert seen(who({"saved_reports": "edit"})) == {own}
        assert seen(who({"saved_reports": "edit", "company_data": "view"})) == {own, erp}
        H = who({"saved_reports": "edit", "company_data": "view", "fms": "view"}, ["d1"])
        assert seen(H) == {own, erp} and client.delete(f"/api/artifacts/{fms}", headers=H).status_code == 404
        assert seen(who({"saved_reports": "edit", "company_data": "view", "fms": "view"}, ["*"])) == {own, erp, fms}
    finally:
        store.execute("DELETE FROM artifacts WHERE id = ANY(%s)", ([fms, erp, plain, own],))


@pytest.mark.db
def test_alerts_and_report_results_follow_data(client, who):
    store.execute("INSERT INTO watches VALUES ('w-fms','FMS alert','SELECT COUNT(*) FROM dept_stage_jobs','>',1,'x',1,7,NULL)")
    store.execute("INSERT INTO reports VALUES ('r-x','R','q','Daily 09:00','x',1,NULL,'Outstanding is 5')")
    try:
        H = who({"reports": "edit", "company_data": "view"})
        assert "FMS alert" not in client.get("/api/watches", headers=H).text
        assert all(x["id"] != "w-fms" for x in client.post("/api/watches/check", headers=H).json())
        assert "Outstanding is 5" in client.get("/api/reports", headers=H).text
        assert "Outstanding is 5" not in client.get("/api/reports", headers=who({"reports": "view"})).text
    finally:
        store.execute("DELETE FROM watches WHERE id='w-fms'")
        store.execute("DELETE FROM reports WHERE id='r-x'")


@pytest.mark.db
def test_bot_instructions_hidden_from_chat_only(client, who):
    fms_bot = next(b for b in client.get("/api/bots", headers=who({"chat": "view"})).json() if b["id"] == "fms")
    assert fms_bot["instructions"] == "" and fms_bot["starters"]
    assert next(b for b in client.get("/api/bots", headers=who({"bots": "view"})).json() if b["id"] == "fms")["instructions"]


@pytest.mark.db
def test_plugins_limited_view(client, who):
    ids = lambda m: {p["id"]: p for p in client.get("/api/plugins", headers=who(m)).json()}  # noqa: E731
    assert set(ids({"chrome": "view"})) == {"chrome"} and set(ids({"computer": "view"})) == {"computer"}
    for_bots = ids({"bots": "edit"})
    assert "warehouse" in for_bots and all(not p["tools"] and p["mcp"] is None for p in for_bots.values())
    assert ids({"connectors": "view"})["warehouse"]["tools"]


@pytest.mark.db
def test_someone_elses_answer_cannot_be_rated(client, who):
    conv, _ = store.ensure_conversation(None, "q", None, BOSS)
    mid = store.add_message(conv, "assistant", "a", {})
    assert client.post(f"/api/messages/{mid}/feedback", json={"rating": -1}, headers=who({"chat": "view"})).status_code == 404
    assert json.dumps(store.rows("SELECT * FROM feedback WHERE message_id=%s", (mid,))) == "[]"


@pytest.mark.db
def test_another_departments_sheet_cannot_be_pulled_in(client, who, two):
    """Adding it to your own department would open its jobs to you."""
    mine, other = two
    store.execute("UPDATE dept_systems SET spreadsheet_id='OTHER-SHEET-1' WHERE id=%s", (other["sys"],))
    H = who({"fms": "edit"}, [mine["dept"]])
    for source in ("shared", "mine"):
        calls = [("POST", "/api/departments/systems/preview", {"spreadsheet_id": "OTHER-SHEET-1", "source": source}),
                 ("POST", f"/api/departments/{mine['dept']}/systems", {"name": "x", "kind": "link", "spreadsheet_id": "OTHER-SHEET-1",
                                                                      "link": "https://a.b", "source": source}),
                 ("PUT", f"/api/fms/systems/{mine['sys']}/setup", {"spreadsheet_id": " OTHER-SHEET-1 ", "source": source,
                                                                  "layout": {"stages": [1]}})]
        for method, path, body in calls:
            assert client.request(method, path, json=body, headers=H).status_code == 403, (path, source)
    assert departments.sheet_closed_to(access.person(who.email), "OTHER-SHEET-1")


@pytest.mark.db
def test_running_a_report_needs_company_data(client, who, monkeypatch):
    from app import orchestrator

    async def run(*a, **k):
        yield {"type": "answer", "text": "Outstanding is 5"}
    monkeypatch.setattr(orchestrator, "run", run)
    store.execute("INSERT INTO reports VALUES ('r-run','R','q','Daily 09:00','x',1,NULL,NULL)")
    try:
        r = client.post("/api/reports/r-run/run", headers=who({"reports": "edit"}))
        assert r.status_code == 403 and "Outstanding" not in r.text
        assert client.post("/api/reports/r-run/run", headers=who({"reports": "edit", "company_data": "view"})).status_code == 200
    finally:
        store.execute("DELETE FROM reports WHERE id='r-run'")


@pytest.mark.db
def test_host_header_cannot_fake_the_path(client):
    for host in ("x/y?", "x/y#", "x/api/health?"):
        assert client.get("/api/memory", headers={"host": host}).status_code == 401, host
