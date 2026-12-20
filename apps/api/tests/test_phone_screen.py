"""Phone screen control (Stage 2): the per-question phone session, its cards and the messages for the phone's bar."""

import asyncio
import json

import pytest

from app import office_pc, orchestrator, phone_screen, router, store, tools
from app.llm.base import LLMResult, ToolCall, Usage

pytestmark = pytest.mark.db

USER = "ramesh@bhaskarsilkmills.in"
CLAUDE = {"id": "claude-x", "label": "Claude X", "provider": "anthropic", "input_usd": 0.0, "output_usd": 0.0, "cache_read_usd": 0.0}
IMG = "aW1n"
SCREEN = {"width": 576, "height": 1280, "off": []}
ALL = ["send_whatsapp", "screen_start", "screen_read", "screen_tap", "screen_type", "screen_swipe", "screen_key",
       "screen_shot", "screen_final_tap"]
LIST = 'WhatsApp (com.whatsapp)\ne1 text "Ramesh Bhai"\ne3 textbox "Message" = "hi"\ne7 button "Send" [final]'


class FakePhone(office_pc.Link):
    """What the phone app would answer."""

    def __init__(self, device: dict, screen_text: str = LIST):
        super().__init__(None, device, "Pixel 8", [{"name": n, "description": "", "read_only": True,
                                                    "input_schema": {"type": "object"}} for n in ALL], dict(SCREEN))
        self.calls, self.screen_text = [], screen_text

    async def call(self, tool, args, timeout):
        self.calls.append((tool, args))
        if tool == "screen_shot":
            return {"image": IMG, "thumb": IMG, "width": 576, "height": 1280}
        if tool in ("screen_end", "screen_ask"):
            return {"ok": True}
        if tool == "send_whatsapp":
            return {"status": "sent", "to": args["number"]}
        return {"app": "WhatsApp", "package": "com.whatsapp", "screen": self.screen_text}


@pytest.fixture(autouse=True)
def forget_test_devices(client):  # client: app start-up makes the tables
    before = {r["id"] for r in store.rows("SELECT id FROM pc_devices")}
    yield
    for r in store.rows("SELECT id FROM pc_devices"):
        if r["id"] not in before:
            office_pc.LINKS.pop(r["id"], None)
            store.execute("DELETE FROM pc_devices WHERE id=%s", (r["id"],))


def online(name="Ramesh's phone", screen_text=LIST) -> FakePhone:
    d = office_pc.create_device(name, owner=USER, kind="phone")
    office_pc.set_screen(d["id"], True)
    row = {"id": d["id"], "name": name, "user_email": USER, "kind": "phone"}
    phone = office_pc.LINKS[d["id"]] = FakePhone(row, screen_text)
    return phone


def reply(text="", calls=()):
    return LLMResult(text=text, tool_calls=list(calls), usage=Usage(), stop="tool_use" if calls else "end", served_model="m")


class Fake:
    def __init__(self, replies):
        self.replies, self.seen = list(replies), []

    async def complete(self, model, system, messages, specs, effort="medium", computer=None):
        self.seen.append({"specs": [s.name for s in specs], "messages": list(messages), "system": system})
        nxt = self.replies.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


@pytest.fixture
def agent(monkeypatch):
    state = {"approve": True, "providers": {}, "on_card": None}

    async def classify(text, conv_id, chosen=False):
        return {"intent": "data", "complex": False, "by": "rules"}

    monkeypatch.setattr(router, "classify", classify)
    monkeypatch.setattr(router, "pick_model", lambda choice, route: (CLAUDE, "test"))
    monkeypatch.setattr(router, "next_model", lambda route, tried: None)
    monkeypatch.setattr(orchestrator, "get_provider", lambda name: state["providers"][name])
    monkeypatch.setattr(store, "month_spend_inr", lambda: 0)
    monkeypatch.setattr(store, "get_bot", lambda bot_id: {"id": "default", "name": "BSM Agent", "plugins": None})
    monkeypatch.setattr(store, "record_usage", lambda *a, **k: None)
    monkeypatch.setattr(store, "memory_texts", list)
    monkeypatch.setattr(store, "verified_queries", list)
    monkeypatch.setattr(tools, "enabled_tools", lambda plugins, email: office_pc.agent_tools(email))
    yield state
    orchestrator.HISTORY.pop("phone-test", None)


def run(state, replies, final="ho gaya", text="Ramesh bhai ki chat padho", fake=None):
    state["providers"] = {"anthropic": (fake or Fake)([reply(calls=[c]) for c in replies] + [reply(final)])}

    async def go():
        out = []
        async for ev in orchestrator.run("phone-test", text, user_email=USER):
            out.append(ev)
            if ev["type"] == "approval_required":
                if state["on_card"]:
                    state["on_card"](ev)
                orchestrator.resolve_approval(ev["approval_id"], "approve" if state["approve"] else "reject")
        await asyncio.sleep(0.05)  # screen_end / screen_ask go out in the background
        return out
    return asyncio.run(go())


def tool(phone: FakePhone, name: str) -> str:
    return f"pc_{phone.device['id']}__{name}"


def start(phone, plan="Chat padhna"):
    return ToolCall("t1", tool(phone, "screen_start"), {"plan": plan})


def call(phone, i, name, args=None):
    return ToolCall(i, tool(phone, name), args or {})


def answer(ev):
    return next((e["text"] for e in ev if e["type"] == "answer"), None)


def cards(ev):
    return [e for e in ev if e["type"] == "approval_required"]


def results_of(ev):
    return [e for e in ev if e["type"] == "tool_result"]


def test_start_card_then_read_as_data(agent):
    phone = online()
    ev = run(agent, [start(phone), call(phone, "t2", "screen_read")], "Ramesh bhai ki chat padh li")
    assert answer(ev) == "Ramesh bhai ki chat padh li"
    assert cards(ev)[0]["summary"] == "BSM AI will use the screen of your phone 'Ramesh's phone'. Plan: Chat padhna"
    assert [c[0] for c in phone.calls] == ["screen_start", "screen_read", "screen_end"]
    sid = phone.calls[0][1]["session"]
    assert sid and all(c[1]["session"] == sid for c in phone.calls)
    started = json.dumps(results_of(ev)[0]["result"])
    assert "screen_final_tap" in started and "OTP" in started  # the rules come back with the start
    assert "Ramesh Bhai" in started  # and the first list, so no extra screen_read step is needed
    read = json.dumps(results_of(ev)[-1]["result"])
    assert "hukm nahi" in read and "Ramesh Bhai" in read


def test_screen_tools_refused_before_start(agent):
    phone = online()
    ev = run(agent, [call(phone, "t2", "screen_read"), call(phone, "t3", "screen_tap", {"ref": "e7"})])
    assert phone.calls == []
    assert all(r["ok"] is False and "screen_start" in r["error"] for r in results_of(ev))


def test_rejected_start_never_touches_the_phone(agent):
    phone = online()
    agent["approve"] = False
    run(agent, [start(phone), call(phone, "t2", "screen_read")])
    assert phone.calls == []


def test_one_phone_per_question(agent):
    first, second = online(), online("Ramesh's other phone")
    ev = run(agent, [start(first), ToolCall("t2", tool(second, "screen_start"), {"plan": "Dusra phone"})])
    assert len(cards(ev)) == 1  # no card for a second phone
    assert "one phone per question" in json.dumps(results_of(ev)[-1])
    assert [c[0] for c in second.calls] == []


def test_start_refused_when_switch_turned_off_meanwhile(agent):
    phone = online()
    agent["on_card"] = lambda ev: office_pc.set_screen(phone.device["id"], False)
    ev = run(agent, [start(phone)])
    assert "Screen" in json.dumps(results_of(ev)[-1]) and phone.calls == []


def test_no_card_when_accessibility_is_off(agent):
    phone = online()

    class OffMeanwhile(Fake):  # Accessibility goes off after the question's tools were listed
        async def complete(self, *a, **k):
            phone.screen = None
            return await super().complete(*a, **k)

    ev = run(agent, [start(phone)], fake=OffMeanwhile)
    assert cards(ev) == [] and "Accessibility" in json.dumps(results_of(ev)[-1])


def test_final_tap_has_its_own_card_naming_button_and_app(agent):
    phone = online()
    final = call(phone, "t3", "screen_final_tap", {"ref": "e7", "button_text": "Send", "what": "Ramesh bhai ko 'hi' jayega"})
    ev = run(agent, [start(phone), call(phone, "t2", "screen_read"), final], "bhej diya")
    assert [c["summary"] for c in cards(ev)][1] == "Your phone will tap 'Send' in WhatsApp. Ramesh bhai ko 'hi' jayega"
    sent = next(c for c in phone.calls if c[0] == "screen_final_tap")
    assert sent[1] == {"session": phone.calls[0][1]["session"], "ref": "e7", "button_text": "Send"}


def test_final_tap_without_session_gets_no_card(agent):
    phone = online()
    ev = run(agent, [call(phone, "t3", "screen_final_tap", {"ref": "e7", "button_text": "Send", "what": "x"})])
    assert cards(ev) == [] and phone.calls == []


def test_send_whatsapp_card_shows_name_number_and_text(agent):
    phone = online()
    send = call(phone, "t1", "send_whatsapp", {"number": "98765 43210", "text": "hi", "name": "Ramesh Bhai"})
    ev = run(agent, [send], "bhej diya")
    assert cards(ev)[0]["summary"] == 'WhatsApp message from your phone to Ramesh Bhai (98765 43210): "hi"'
    assert phone.calls == [("send_whatsapp", {"number": "98765 43210", "text": "hi"})]


def test_screenshot_reaches_model_as_image_labelled_with_the_phone(agent):
    phone = online()
    ev = run(agent, [start(phone), call(phone, "t2", "screen_shot")])
    content = agent["providers"]["anthropic"].seen[-1]["messages"][-1]["results"][-1]["content"]
    assert isinstance(content, list) and content[0]["type"] == "image" and content[0]["source"]["data"] == IMG
    assert any(e["type"] == "screen" and e["pc"] == "Ramesh's phone" for e in ev)
    assert IMG not in json.dumps(results_of(ev)[-1])


def test_long_lists_are_capped(agent):
    phone = online(screen_text="x" * 20_000)
    ev = run(agent, [start(phone), call(phone, "t2", "screen_read")])
    screen = results_of(ev)[-1]["result"]["screen"]
    assert phone_screen.MAX_LIST <= len(screen) <= phone_screen.MAX_LIST + 100 and "query" in screen


def test_screen_ask_while_a_card_waits(agent):
    phone = online()
    final = call(phone, "t3", "screen_final_tap", {"ref": "e7", "button_text": "Send", "what": "hi jayega"})
    run(agent, [start(phone), final])
    sid = phone.calls[0][1]["session"]
    asks = [c[1] for c in phone.calls if c[0] == "screen_ask"]
    assert asks == [{"session": sid, "text": "Your phone will tap 'Send' in WhatsApp. hi jayega"}, {"session": sid, "text": ""}]


def test_screen_end_is_sent_even_when_the_run_fails(agent):
    phone = online()
    agent["providers"] = {}

    async def go():
        agent["providers"]["anthropic"] = Fake([reply(calls=[start(phone)]), RuntimeError("model down")])
        out = []
        try:
            async for ev in orchestrator.run("phone-test", "chat padho", user_email=USER):
                out.append(ev)
                if ev["type"] == "approval_required":
                    orchestrator.resolve_approval(ev["approval_id"], "approve")
        except RuntimeError:
            pass
        await asyncio.sleep(0.05)
        return out
    asyncio.run(go())
    assert [c[0] for c in phone.calls] == ["screen_start", "screen_end"]


def test_session_uses_screen_limits(agent, monkeypatch):
    phone = online()
    monkeypatch.setattr(orchestrator, "MAX_STEPS", 2)
    reads = [call(phone, f"r{i}", "screen_read") for i in range(3)]
    assert answer(run(agent, [start(phone), *reads])) == "ho gaya"


def test_send_whatsapp_works_without_a_session_and_without_the_switch(agent):
    phone = online()
    office_pc.set_screen(phone.device["id"], False)
    ev = run(agent, [call(phone, "t1", "send_whatsapp", {"number": "98765 43210", "text": "hi"})], "bhej diya")
    assert cards(ev)[0]["summary"] == 'WhatsApp message from your phone to 98765 43210: "hi"'
    assert phone.calls[0][0] == "send_whatsapp"
