"""Office PC screen control, server side: a fake PC link and a fake Claude."""

import asyncio

import pytest

from app import office_pc, orchestrator, router, store, tools
from app.errors import ToolInputError
from app.llm import anthropic_provider
from app.llm.base import LLMResult, ToolCall, Usage, content_text

CLAUDE = {"id": "claude-x", "label": "Claude X", "provider": "anthropic", "input_usd": 0.0, "output_usd": 0.0, "cache_read_usd": 0.0}
GROQ = {"id": "groq-x", "label": "Groq X", "provider": "groq", "input_usd": 0.0, "output_usd": 0.0, "cache_read_usd": 0.0}
DEV = "5c4ee000"
START = f"pc_{DEV}__screen_control"
IMG = "aW1n"  # base64 of "img"


def reply(text="", calls=(), model="m"):
    return LLMResult(text=text, tool_calls=list(calls), usage=Usage(), stop="tool_use" if calls else "end", served_model=model)


def comp(i, member, inp=None):
    return ToolCall(f"c{i}", member, inp or {}, toolset="computer")


class Fake:
    def __init__(self, replies):
        self.replies, self.seen = list(replies), []

    async def complete(self, model, system, messages, specs, effort="medium", computer=None):
        self.seen.append({"specs": [s.name for s in specs], "computer": computer, "messages": list(messages),
                          "model": model})
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


class FakeLink(office_pc.Link):
    def __init__(self, fail_on=()):
        super().__init__(None, {"id": DEV, "name": "Accounts PC"}, "ACCOUNTS-PC", [],
                         {"width": 1920, "height": 1080, "off": ["hold_key", "left_mouse_down", "left_mouse_up"]})
        self.calls, self.fail_on = [], set(fail_on)

    async def call(self, tool, args, timeout):
        self.calls.append((tool, args))
        member = args["member"]
        if member in self.fail_on:
            raise ToolInputError("Kisi ne PC pe mouse hilaya")
        if member == "screenshot":
            return {"image": IMG, "thumb": IMG, "width": 1280, "height": 720}
        return {"text": "OK"}


@pytest.fixture
def pc(monkeypatch):
    state = {"switch": True, "link": FakeLink()}
    monkeypatch.setattr(office_pc, "screen_switch", lambda device_id: state["switch"])
    office_pc.LINKS[DEV] = state["link"]
    yield state
    office_pc.LINKS.pop(DEV, None)


@pytest.fixture
def agent(monkeypatch, pc):
    state = {"first": CLAUDE, "providers": {}, "approve": True}

    async def classify(text, conv_id, chosen=False):
        return {"intent": "data", "complex": False, "by": "rules"}

    monkeypatch.setattr(router, "classify", classify)
    monkeypatch.setattr(router, "pick_model", lambda choice, route: (state["first"], "test"))
    monkeypatch.setattr(router, "next_model", lambda route, tried: GROQ if GROQ["id"] not in tried else None)
    monkeypatch.setattr(orchestrator, "get_provider", lambda name: state["providers"][name])
    monkeypatch.setattr(store, "month_spend_inr", lambda: 0)
    monkeypatch.setattr(store, "get_bot", lambda bot_id: {"id": "default", "name": "BSM Agent", "plugins": None})
    monkeypatch.setattr(store, "record_usage", lambda *a, **k: None)
    monkeypatch.setattr(store, "memory_texts", lambda: [])
    monkeypatch.setattr(store, "verified_queries", lambda: [])
    monkeypatch.setattr(tools, "enabled_tools", lambda plugins, email: office_pc.agent_tools())
    yield state
    orchestrator.HISTORY.pop("screen-test", None)


def run(state, text="Accounts PC pe ERP kholo", model_choice="auto"):
    async def go():
        out = []
        async for ev in orchestrator.run("screen-test", text, model_choice):
            out.append(ev)
            if ev["type"] == "approval_required":
                orchestrator.resolve_approval(ev["approval_id"], "approve" if state["approve"] else "reject")
        return out
    return asyncio.run(go())


def answer(ev):
    return next((e["text"] for e in ev if e["type"] == "answer"), None)


# ---- the tool exists only with both switches on ----------------------------------------

def test_screen_tool_needs_both_switches(pc):
    names = lambda: [t.spec.name for t in office_pc.agent_tools() if t.plugin == f"pc_{DEV}"]
    assert names() == [START]
    t = next(t for t in office_pc.agent_tools() if t.spec.name == START)
    assert t.needs_approval and t.fixed_input and t.claude_only
    pc["switch"] = False  # admin turned it off
    assert names() == []
    pc["switch"], pc["link"].screen = True, None  # the PC's own config has it off
    assert names() == []


def test_toolset_turns_off_what_the_pc_lacks():
    ts = office_pc.toolset({"off": ["hold_key", "bogus"]})
    assert ts == {"type": "computer_toolset_20260801", "configs": {"hold_key": {"enabled": False}}}


# ---- a screen session in a question ----------------------------------------------------

def test_approved_session_sends_toolset_and_runs_on_pc(agent, pc):
    claude = Fake([
        reply(calls=[ToolCall("t1", START, {"plan": "ERP kholna, outstanding report"})]),
        reply(calls=[comp(1, "screenshot"), comp(2, "left_click", {"coordinate": [640, 360]})]),
        reply("Report khul gayi."),
    ])
    agent["providers"] = {"anthropic": claude}
    ev = run(agent)
    assert answer(ev) == "Report khul gayi."
    assert claude.seen[0]["computer"] is None  # no screen until approved
    assert claude.seen[1]["computer"]["type"] == "computer_toolset_20260801"
    assert [a["member"] for _, a in pc["link"].calls] == ["screenshot", "left_click"]
    assert pc["link"].calls[1][1]["input"] == {"coordinate": [640, 360]}
    card = next(e for e in ev if e["type"] == "approval_required")
    assert "Accounts PC" in card["summary"] and "outstanding" in card["summary"]
    # what Claude gets back: an image block for the screenshot, toolset_name echoed
    results = claude.seen[2]["messages"][-1]["results"]
    assert results[0]["toolset"] == "computer"
    assert results[0]["content"][0]["type"] == "image"
    assert results[0]["content"][0]["source"]["data"] == IMG
    assert results[1]["content"] == [{"type": "text", "text": "OK"}]
    shots = [e for e in ev if e["type"] == "screen"]
    assert len(shots) == 1 and shots[0]["image"].startswith("data:image/jpeg;base64,")


SONNET = {"id": "claude-sonnet-x", "label": "Claude Sonnet X", "provider": "anthropic", "has_key": True}


@pytest.fixture
def screen_model(monkeypatch):
    monkeypatch.setattr(orchestrator, "SCREEN_MODEL", SONNET["id"])
    monkeypatch.setattr(orchestrator.catalog, "find", lambda mid: SONNET if mid == SONNET["id"] else CLAUDE)
    monkeypatch.setattr(router, "available", lambda m: bool(m))


def session_replies():
    return [reply(calls=[ToolCall("t1", START, {"plan": "ERP kholna"})]),
            reply(calls=[comp(1, "screenshot")]),
            reply("Ho gaya.")]


def test_screen_session_moves_to_the_screen_model(agent, pc, screen_model):
    claude = Fake(session_replies())
    agent["providers"] = {"anthropic": claude}
    ev = run(agent)
    assert answer(ev) == "Ho gaya."
    # the question starts on its own model; once the screen session is approved, every step uses the screen model
    assert [s["model"] for s in claude.seen] == [CLAUDE["id"], SONNET["id"], SONNET["id"]]
    routes = [e for e in ev if e["type"] == "route"]
    assert routes[-1]["model"] == SONNET["id"] and "screen" in routes[-1]["reason"].lower()


def test_a_chosen_model_keeps_the_screen_session(agent, pc, screen_model):
    claude = Fake(session_replies())
    agent["providers"] = {"anthropic": claude}
    run(agent, model_choice=CLAUDE["id"])  # the person picked the model themselves
    assert {s["model"] for s in claude.seen} == {CLAUDE["id"]}


def test_no_screen_model_keeps_the_question_model(agent, pc, screen_model, monkeypatch):
    monkeypatch.setattr(orchestrator, "SCREEN_MODEL", "")
    claude = Fake(session_replies())
    agent["providers"] = {"anthropic": claude}
    run(agent)
    assert {s["model"] for s in claude.seen} == {CLAUDE["id"]}


def test_unavailable_screen_model_keeps_the_question_model(agent, pc, screen_model, monkeypatch):
    monkeypatch.setattr(router, "available", lambda m: bool(m) and m["id"] != SONNET["id"])  # no key or turned off
    claude = Fake(session_replies())
    agent["providers"] = {"anthropic": claude}
    run(agent)
    assert {s["model"] for s in claude.seen} == {CLAUDE["id"]}


def test_follow_up_question_still_declares_toolset_but_cannot_act(agent, pc):
    """Claude rejects computer calls in the history unless the toolset is declared; a new question has no session."""
    claude = Fake([
        reply(calls=[ToolCall("t1", START, {"plan": "Screen dekhna"})]),
        reply(calls=[comp(1, "screenshot")]),
        reply("Dekh liya."),
        reply(calls=[comp(2, "left_click", {"coordinate": [1, 1]})]),
        reply("Theek hai."),
    ])
    agent["providers"] = {"anthropic": claude}
    run(agent)
    run(agent, "ab kya dikh raha hai?")
    assert claude.seen[3]["computer"]["type"] == "computer_toolset_20260801"
    assert len(pc["link"].calls) == 1  # the second question never reached the PC
    err = claude.seen[4]["messages"][-1]["results"][0]
    assert err["is_error"] and "screen_control" in err["content"][0]["text"]


def test_rejected_session_never_touches_the_pc(agent, pc):
    agent["approve"] = False
    claude = Fake([reply(calls=[ToolCall("t1", START, {"plan": "ERP"})]), reply("Theek hai, nahi kiya.")])
    agent["providers"] = {"anthropic": claude}
    run(agent)
    assert pc["link"].calls == [] and claude.seen[1]["computer"] is None


def test_failed_action_stops_rest_of_batch(agent, pc):
    pc["link"].fail_on = {"left_click"}
    claude = Fake([
        reply(calls=[ToolCall("t1", START, {"plan": "ERP"})]),
        reply(calls=[comp(1, "screenshot"), comp(2, "left_click", {"coordinate": [1, 1]}), comp(3, "type", {"text": "x"})]),
        reply("Ruk gaya."),
    ])
    agent["providers"] = {"anthropic": claude}
    run(agent)
    assert [a["member"] for _, a in pc["link"].calls] == ["screenshot", "left_click"]
    results = claude.seen[2]["messages"][-1]["results"]
    assert results[1]["is_error"] and "mouse" in content_text(results[1]["content"])
    assert results[2]["is_error"]
    assert content_text(results[2]["content"]) == "Not executed: an earlier computer action in this turn failed."


def test_computer_call_without_session_is_refused(agent, pc):
    claude = Fake([reply(calls=[comp(1, "left_click", {"coordinate": [1, 1]})]), reply("ok")])
    agent["providers"] = {"anthropic": claude}
    run(agent)
    assert pc["link"].calls == []
    assert claude.seen[1]["messages"][-1]["results"][0]["is_error"]


def test_session_uses_screen_limits(agent, pc, monkeypatch):
    monkeypatch.setattr(orchestrator, "MAX_STEPS", 2)
    monkeypatch.setattr(orchestrator, "SCREEN_MAX_STEPS", 4)
    claude = Fake([reply(calls=[ToolCall("t1", START, {"plan": "ERP"})])]
                  + [reply(calls=[comp(i, "screenshot")]) for i in range(10)])
    agent["providers"] = {"anthropic": claude}
    ev = run(agent)
    assert len(claude.seen) == 4 and "4 steps" in answer(ev)


def test_claude_failure_in_session_does_not_hand_over(agent, pc):
    from app.llm.base import LLMError
    claude = Fake([reply(calls=[ToolCall("t1", START, {"plan": "ERP"})]), LLMError("limit")])
    groq = Fake([reply("main groq hoon")])
    agent["providers"] = {"anthropic": claude, "groq": groq}
    ev = run(agent)
    assert groq.seen == [] and "screen control" in answer(ev)


def test_screen_tool_hidden_from_non_claude(agent, pc):
    agent["first"] = GROQ
    groq = Fake([reply("Claude chuno")])
    agent["providers"] = {"groq": groq}
    run(agent)
    assert START not in groq.seen[0]["specs"]


# ---- history and providers ------------------------------------------------------------

def test_content_text_for_other_providers():
    blocks = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": IMG}},
              {"type": "text", "text": "OK"}]
    assert content_text(blocks) == "[screenshot]\nOK"
    assert content_text("plain") == "plain"


def test_claude_messages_echo_toolset():
    hist = [{"role": "tool", "results": [{"id": "c1", "name": "screenshot", "toolset": "computer", "is_error": False,
                                           "content": [{"type": "text", "text": "OK"}]}]}]
    block = anthropic_provider._to_claude(hist, set(), False)[0]["content"][0]
    assert block["toolset_name"] == "computer" and block["content"] == [{"type": "text", "text": "OK"}]


def test_claude_reply_keeps_toolset_name():
    data = {"content": [{"type": "tool_use", "id": "c1", "name": "left_click", "toolset_name": "computer",
                         "input": {"coordinate": [1, 2]}}], "stop_reason": "tool_use", "model": "claude-x"}
    totals = {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0,
              "cache_creation_input_tokens": 0, "web_search_requests": 0, "ephemeral_1h_input_tokens": 0}
    res = asyncio.run(anthropic_provider.AnthropicProvider.__new__(anthropic_provider.AnthropicProvider)
                      ._result("claude-x", data, totals, None))
    assert res.tool_calls[0].toolset == "computer"


@pytest.mark.db
def test_saved_steps_have_no_screenshot(client, monkeypatch):
    async def fake_run(*a, **k):
        yield {"type": "screen", "step": 1, "pc": "Accounts PC", "image": "data:image/jpeg;base64," + IMG}
        yield {"type": "answer", "text": "ho gaya"}
        yield {"type": "done", "steps": 1}

    saved = []
    real_add = store.add_message
    monkeypatch.setattr(orchestrator, "run", fake_run)
    monkeypatch.setattr(store, "add_message", lambda conv, role, text, meta=None: saved.append(meta) or real_add(conv, role, text, meta))
    H = {"authorization": "Bearer " + client.post("/api/login", json={"password": "test-password"}).json()["token"]}
    body = client.post("/api/chat", json={"message": "screen test"}, headers=H).text
    assert IMG in body  # the live view got the picture
    steps = next(m for m in saved if m and "steps" in m)["steps"]
    assert steps == [{"type": "screen", "step": 1, "pc": "Accounts PC"}]
