"""Permission mode: in Auto, a write runs without the card only when the person may use Auto and the tool allows that
call. Everything else still shows the card (needs Postgres)."""

import asyncio
import json
import uuid

import pytest
from conftest import give_access
from test_access_chat import Script, fake
from test_fallback import agent  # noqa: F401  (fixture: fake models)

from app import access, auth, drive_edit, main, office_pc, orchestrator, store, tools

pytestmark = pytest.mark.db
BASE = {"chat": "view", "company_data": "view"}
AUTO = {**BASE, "auto_mode": "view"}


def write_tool(name, calls, auto=None):
    t = fake(name, "docs", calls, approval=True)
    t.auto = auto
    return t


@pytest.fixture
def run(client, agent, monkeypatch):  # noqa: F811
    email = f"p{uuid.uuid4().hex[:8]}@example.com"

    def go(script, tool_list, modules=AUTO, auto=True, on_event=lambda ev: None):
        give_access([email], modules)
        agent["pa"] = script
        monkeypatch.setattr(tools, "enabled_tools", lambda plugins, e: tool_list)

        async def chat():
            out = []
            async for ev in orchestrator.run("fallback-test", "q", user_email=email, person=access.person(email), auto=auto):
                out.append(ev)
                on_event(ev)
                if ev["type"] == "approval_required":
                    assert orchestrator.resolve_approval(ev["approval_id"], "reject", by=email)
            return out
        return asyncio.run(chat())

    go.email = email
    yield go
    store.execute("DELETE FROM accounts WHERE email=%s", (email,))


def types(events):
    return [e["type"] for e in events]


def test_auto_runs_the_write_without_a_card(run):
    calls = []
    events = run(Script(["write"]), [write_tool("write", calls, auto=lambda a: True)])
    assert calls == [("write", {})]
    assert "approval_required" not in types(events)
    done = next(e for e in events if e["type"] == "auto_approved")
    assert done["tool"] == "write" and done["id"] == "c0" and done["summary"] == "write will run" and done["card"] is None
    order = types(events)
    assert order.index("tool_call") < order.index("auto_approved") < order.index("tool_result")


def test_ask_mode_shows_the_card(run):
    calls = []
    events = run(Script(["write"]), [write_tool("write", calls, auto=lambda a: True)], auto=False)
    assert calls == [] and "approval_required" in types(events) and "auto_approved" not in types(events)


def test_auto_without_access_shows_the_card(run):
    calls = []
    events = run(Script(["write"]), [write_tool("write", calls, auto=lambda a: True)], modules=BASE)
    assert calls == [] and "approval_required" in types(events)


def test_auto_taken_away_mid_answer(run):
    calls = []

    def on_event(ev):
        if ev["type"] == "tool_result":
            access.update(run.email, modules=BASE, by="admin@example.com")
    events = run(Script(["write"], ["write"]), [write_tool("write", calls, auto=lambda a: True)], on_event=on_event)
    assert calls == [("write", {})]  # the second write waited for a card, which was cancelled
    assert types(events).count("auto_approved") == 1 and types(events).count("approval_required") == 1


def test_tool_without_auto_always_asks(run):
    calls = []
    events = run(Script(["send"]), [write_tool("send", calls, auto=None)])
    assert calls == [] and "approval_required" in types(events)


def test_auto_refused_or_failing_check_asks(run):
    def broken(args):
        raise RuntimeError("database gone")

    calls = []
    events = run(Script(["no", "broken"]), [write_tool("no", calls, auto=lambda a: False),
                                             write_tool("broken", calls, auto=broken)])
    assert calls == [] and types(events).count("approval_required") == 2


def test_auto_mode_is_an_on_off_module_admins_have():
    assert access.MODULES["auto_mode"] == ("view",)
    assert main.MODULE_LABELS["auto_mode"] == "Auto mode in chat"
    assert access.Person("boss@example.com", admin=True).can("auto_mode")
    assert not access.Person("staff@example.com", modules=BASE).can("auto_mode")


# ---- which tools may skip the card -------------------------------------------------------------

def test_sheet_and_drive_writes_allow_auto():
    assert tools.SHEET_TOOLS["sheet_edit_apply"].auto({"plan_id": "x"}) is True
    assert tools.DRIVE_EDIT_TOOLS["mydrive_sheet_edit_apply"].auto({"plan_id": "x"}) is True
    assert tools.DRIVE_EDIT_TOOLS["mydrive_change_apply"].auto is not None
    assert tools.TOOLS["wa_send"].auto is None


def test_drive_plan_with_trash_asks(monkeypatch):
    plans = {"p1": {"actions": [{"action": "rename"}, {"action": "move"}, {"action": "doc_append"}]},
             "p2": {"actions": [{"action": "rename"}, {"action": "trash"}]}}
    monkeypatch.setattr(drive_edit, "_plan", lambda plan_id, email: plans.get(plan_id))
    assert drive_edit.without_trash("p1", "a@example.com")
    assert not drive_edit.without_trash("p2", "a@example.com")
    assert not drive_edit.without_trash("missing", "a@example.com")
    auto = tools.DRIVE_EDIT_TOOLS["mydrive_change_apply"].auto
    assert auto({"plan_id": "p1"}) and not auto({"plan_id": "p2"})


PC_TOOLS = [{"name": n, "description": n, "read_only": ro, "input_schema": {"type": "object", "properties": {}}}
            for n, ro in (("list_files", True), ("run_task", False), ("open_url", False))]


def test_only_tasks_on_own_pc_allow_auto(client):
    own, office = f"t{uuid.uuid4().hex[:8]}", f"t{uuid.uuid4().hex[:8]}"
    me = "ramesh@example.com"
    office_pc.LINKS[own] = office_pc.Link(None, {"id": own, "name": "Mera PC", "user_email": me}, "WIN", PC_TOOLS,
                                          {"width": 1280, "height": 720, "off": []})
    office_pc.LINKS[office] = office_pc.Link(None, {"id": office, "name": "Accounts PC", "user_email": None}, "WIN",
                                             PC_TOOLS)
    try:
        got = {t.spec.name: t for t in office_pc.agent_tools(me)}
    finally:
        office_pc.LINKS.pop(own, None)
        office_pc.LINKS.pop(office, None)
    assert got[f"pc_{own}__run_task"].auto({"task": "x"}) is True
    assert got[f"pc_{own}__open_url"].auto is None
    assert got[f"pc_{office}__run_task"].auto is None
    assert all(got[n].auto is None for n in got if n.endswith("__screen_control"))


# ---- the chat request -------------------------------------------------------------------------

def test_chat_request_carries_the_mode(client, monkeypatch):
    seen = []

    async def fake_run(*a, auto=False, **k):
        seen.append(auto)
        yield {"type": "answer", "text": "ok"}
        yield {"type": "done", "steps": 1, "rows_read": 0, "seconds": 0.1, "cost_inr": 0, "models": []}

    monkeypatch.setattr(orchestrator, "run", fake_run)
    H = {"authorization": "Bearer " + auth.make_token("someone@bhaskarsilkmills.in")[0]}
    give_access(["someone@bhaskarsilkmills.in"])
    for body, want in (({}, False), ({"permission": "ask"}, False), ({"permission": "auto"}, True)):
        r = client.post("/api/chat", json={"message": "mode test", **body}, headers=H)
        assert r.status_code == 200 and json.loads(r.text.splitlines()[0][6:])["type"] == "conversation"
        assert seen[-1] is want
    assert client.post("/api/chat", json={"message": "mode test", "permission": "maybe"}, headers=H).status_code == 422
