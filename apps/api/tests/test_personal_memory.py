"""Personal memory: each person's own lines, saved by the AI with a tool, read in every chat, seen and changed only by
them; and a chat's history rebuilt from its saved messages after a restart (needs Postgres)."""

import asyncio
import uuid

import pytest
from conftest import give_access
from test_fallback import agent  # noqa: F401  (fixture: fake models)

from app import access, access_rules, auth, orchestrator, personal_memory as pm, store, tools
from app.errors import ToolInputError
from app.llm.base import LLMResult, ToolCall, Usage

pytestmark = pytest.mark.db


@pytest.fixture
def me(client):
    email = f"m{uuid.uuid4().hex[:8]}@example.com"
    yield email
    store.execute("DELETE FROM user_memory WHERE user_email=%s", (email,))
    store.execute("DELETE FROM accounts WHERE email=%s", (email,))


# ---- saving, forgetting, listing -------------------------------------------------------------

def test_save_lists_newest_first_and_skips_duplicates(me):
    a = pm.save(me, "  Reports in lakh.  ", "conv1")
    assert a["status"] == "saved" and a["text"] == "Reports in lakh." and a["id"]
    b = pm.save(me, "My department is Weaving.")
    assert pm.save(me, "reports in lakh.")["status"] == "already"
    assert [x["text"] for x in pm.lines(me)] == ["My department is Weaving.", "Reports in lakh."]
    assert {x["id"] for x in pm.lines(me)} == {a["id"], b["id"]}


@pytest.mark.parametrize("text", ["", "   ", "x" * (pm.MAX_CHARS + 1), "My card is 4111 1111 1111 1111",
                                  "account 12345678901234", "my password is tiger", "OTP 4821", "atm PIN 1234"])
def test_refuses_empty_long_and_secret_text(me, text):
    with pytest.raises(ToolInputError):
        pm.save(me, text)
    assert pm.lines(me) == []


def test_phone_numbers_are_fine(me):
    assert pm.save(me, "Manager's phone is +91 98765 43210")["status"] == "saved"


def test_no_email_no_memory():
    with pytest.raises(ToolInputError):
        pm.save("", "Reports in lakh.")
    assert pm.lines("") == [] and pm.prompt_section("") == ""


def test_full_list_asks_what_to_forget(me, monkeypatch):
    monkeypatch.setattr(pm, "MAX_LINES", 2)
    pm.save(me, "one")
    pm.save(me, "two")
    full = pm.save(me, "three")
    assert full["status"] == "full" and "forget" in full["message"].lower()
    assert len(pm.lines(me)) == 2


def test_forget_only_own_lines(me):
    other = f"o{uuid.uuid4().hex[:8]}@example.com"
    mine, theirs = pm.save(me, "mine"), pm.save(other, "theirs")
    try:
        assert not pm.forget(me, theirs["id"])
        assert [x["text"] for x in pm.lines(other)] == ["theirs"]
        assert pm.forget(me, mine["id"]) and pm.lines(me) == []
    finally:
        store.execute("DELETE FROM user_memory WHERE user_email=%s", (other,))


def test_prompt_section_lists_lines_with_ids(me):
    line = pm.save(me, "Reports in lakh.")
    text = pm.prompt_section(me)
    assert f"[{line['id']}] Reports in lakh." in text and "memory_save" in text
    assert "(kuch nahi)" in pm.prompt_section(f"n{uuid.uuid4().hex[:6]}@example.com")


def test_user_memory_is_hidden_from_the_ai_sql(client):
    from app import db
    assert "user_memory" in db.APP_TABLES


# ---- the chat tools ---------------------------------------------------------------------------

def test_tools_offered_only_with_an_email(as_full):
    assert {"memory_save", "memory_forget"} <= {t.spec.name for t in tools.enabled_tools(None, "a@example.com")}
    assert not {"memory_save", "memory_forget"} & {t.spec.name for t in tools.enabled_tools(None, "")}
    t = tools.MEMORY_TOOLS["memory_save"]
    assert t.plugin is None and not t.needs_approval and tools.module_for(t) is None


@pytest.fixture
def as_full():
    token = access.CURRENT.set(access.FULL)
    yield
    access.CURRENT.reset(token)


class SaveThenAnswer:
    def __init__(self, calls):
        self.calls, self.n = calls, 0

    async def complete(self, model, system, messages, specs, **_):
        self.n += 1
        self.system = system
        if self.n == 1:
            return LLMResult("", [ToolCall("t1", *c) for c in self.calls], Usage(), "tool_use", "model-a")
        return LLMResult("yaad rakh liya", [], Usage(), "end", "model-a")


def test_chat_saves_without_a_card(me, agent, monkeypatch):  # noqa: F811
    give_access([me], {"chat": "view"})
    script = SaveThenAnswer([("memory_save", {"text": "Reports in lakh."})])
    agent["pa"] = script
    monkeypatch.setattr(tools, "enabled_tools", lambda plugins, email: list(tools.MEMORY_TOOLS.values()))

    async def go():
        return [ev async for ev in orchestrator.run("fallback-test", "yaad rakhna: lakh", user_email=me,
                                                    person=access.person(me))]
    events = asyncio.run(go())
    assert "approval_required" not in [e["type"] for e in events]
    result = next(e for e in events if e["type"] == "tool_result")
    assert result["ok"] and result["result"]["status"] == "saved" and result["result"]["text"] == "Reports in lakh."
    assert [x["text"] for x in pm.lines(me)] == ["Reports in lakh."]


def test_system_prompt_has_the_persons_lines(me, monkeypatch):
    pm.save(me, "Reports in lakh.")
    monkeypatch.setattr(store, "get_bot", lambda bot_id: {"id": "default", "name": "BSM Agent", "plugins": None})
    assert "Reports in lakh." in orchestrator.system_prompt(None, "", False, me)
    assert "Reports in lakh." not in orchestrator.system_prompt(None, "", False, "someone-else@example.com")


# ---- routes -----------------------------------------------------------------------------------

def H(email):
    return {"authorization": "Bearer " + auth.make_token(email)[0]}


def test_routes_show_and_change_only_own_lines(client, me):
    give_access([me], {"chat": "view"})
    other = f"o{uuid.uuid4().hex[:8]}@example.com"
    theirs = pm.save(other, "theirs")
    try:
        r = client.post("/api/my-memory", json={"text": "Reports in lakh."}, headers=H(me))
        assert r.status_code == 200 and r.json()["status"] == "saved"
        assert [x["text"] for x in client.get("/api/my-memory", headers=H(me)).json()["lines"]] == ["Reports in lakh."]
        assert client.delete(f"/api/my-memory/{theirs['id']}", headers=H(me)).status_code == 404
        assert client.post("/api/my-memory", json={"text": "my password is x"}, headers=H(me)).status_code == 400
        mine = pm.lines(me)[0]["id"]
        assert client.delete(f"/api/my-memory/{mine}", headers=H(me)).status_code == 200 and pm.lines(me) == []
    finally:
        store.execute("DELETE FROM user_memory WHERE user_email=%s", (other,))


def test_routes_need_a_signed_in_email(client):
    pw = {"authorization": "Bearer " + client.post("/api/login", json={"password": "test-password"}).json()["token"]}
    assert client.post("/api/my-memory", json={"text": "x"}, headers=pw).status_code == 400


def test_routes_have_access_rules():
    assert access_rules.need_for("GET", "/api/my-memory") == "chat:view"
    assert access_rules.need_for("DELETE", "/api/my-memory/abc") == "chat:view"


# ---- history after a restart --------------------------------------------------------------------

def test_history_rebuilt_from_saved_messages(client):
    conv, _ = store.ensure_conversation(None, "pehla sawaal", None, "a@example.com")
    for role, text in [("assistant", "orphan answer"), ("user", "q1"), ("assistant", "a1"), ("user", "q2 (crashed)"),
                       ("user", "q3"), ("assistant", "a3"), ("user", "now")]:
        store.add_message(conv, role, text)
    orchestrator.HISTORY.pop(conv, None)
    h = orchestrator._restore_history(conv)
    assert [(m["role"], m.get("content") or m.get("text")) for m in h] == [
        ("user", "q1"), ("assistant", "a1"), ("user", "q3"), ("assistant", "a3")]
    assert h[1]["tool_calls"] == [] and h[1]["raw"] is None


def test_history_keeps_the_last_20(client):
    conv, _ = store.ensure_conversation(None, "q", None, "a@example.com")
    for i in range(15):
        store.add_message(conv, "user", f"q{i}")
        store.add_message(conv, "assistant", f"a{i}")
    store.add_message(conv, "user", "now")
    h = orchestrator._restore_history(conv)
    assert len(h) == 20 and h[0]["content"] == "q5" and h[-1]["text"] == "a14"
