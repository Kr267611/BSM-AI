"""Chrome extension, server side: pairing, the per-question session, and the agent tools (fake extension)."""

import asyncio
import hashlib
import json

import pytest
from starlette.websockets import WebSocketDisconnect

from conftest import give_access

from app import access, auth, chrome_link, office_pc, orchestrator, router, store, tools
from app.errors import ToolInputError
from app.llm.base import LLMResult, ToolCall, Usage

pytestmark = pytest.mark.db

USER = "deepak@bhaskarsilkmills.in"
OTHER = "boss@bhaskarsilkmills.in"
CLAUDE = {"id": "claude-x", "label": "Claude X", "provider": "anthropic", "input_usd": 0.0, "output_usd": 0.0, "cache_read_usd": 0.0}
IMG = "aW1n"


def H(email):
    return {"authorization": "Bearer " + auth.make_token(email)[0]}


def password_login(client):
    return {"authorization": "Bearer " + client.post("/api/login", json={"password": "test-password"}).json()["token"]}


@pytest.fixture(autouse=True)
def clean(client):  # client: app start-up makes the tables
    yield
    store.execute("DELETE FROM chrome_devices WHERE user_email IN (%s, %s)", (USER, OTHER))
    chrome_link.LINKS.clear()
    chrome_link.STOPPED.clear()


class FakeChrome(office_pc.Link):
    """What the extension would answer."""

    def __init__(self, email, device_id):
        super().__init__(None, {"id": device_id, "name": "Office Chrome", "user_email": email}, "Chrome 130", [])
        self.calls = []

    async def call(self, tool, args, timeout):
        self.calls.append((tool, args))
        if tool == "read":
            return {"url": "https://seller.indiamart.com/leads", "title": "Leads", "text": "Lead: Ramesh, 200 m",
                    "elements": [{"ref": "e1", "role": "button", "name": "Search"}]}
        if tool == "screenshot":
            return {"image": IMG, "thumb": IMG, "width": 1280, "height": 720}
        if tool in ("open", "new_tab"):
            return {"url": args["url"], "title": "Page", "text": "", "elements": []}
        if tool == "tabs":
            return {"tabs": [
                {"id": 5, "url": "https://seller.indiamart.com/leads", "title": "Yarn leads", "active": True, "current": True, "bsm": True},
                {"id": 6, "url": "https://netbanking.hdfcbank.com/home", "title": "My bank", "active": False},
                {"id": 7, "url": "chrome://settings", "title": "Settings", "active": False},
                {"id": "x", "url": "https://bad.example", "title": "bad id"}]}
        if tool in ("switch_tab", "back", "forward"):
            return {"url": "https://seller.indiamart.com/leads", "title": "Leads", "text": "Lead", "elements": []}
        return {"ok": True}


def online(email, device_id="dev00001"):
    store.execute("INSERT INTO chrome_devices VALUES (%s,%s,%s,%s,%s,NULL,0) ON CONFLICT (id) DO NOTHING",
                  (device_id, email, "Office Chrome", "x" + device_id, 1.0))
    link = FakeChrome(email, device_id)
    chrome_link.LINKS[device_id] = link
    return link


def names(email):
    return sorted(t.spec.name for t in chrome_link.agent_tools(email))


# ---- pairing ---------------------------------------------------------------------------

def test_pairing_key_once_hash_only(client):
    r = client.post("/api/chrome/devices", json={"name": "Office laptop"}, headers=H(USER))
    assert r.status_code == 200
    d = r.json()
    assert d["key"].startswith("bsmcr_")
    row = store.rows("SELECT * FROM chrome_devices WHERE id=%s", (d["id"],))[0]
    assert row["user_email"] == USER and row["key_hash"] == hashlib.sha256(d["key"].encode()).hexdigest()
    mine = client.get("/api/chrome/devices", headers=H(USER)).json()
    assert [x["id"] for x in mine] == [d["id"]] and "key" not in mine[0]
    assert client.get("/api/chrome/devices", headers=H(OTHER)).json() == []
    assert client.delete(f"/api/chrome/devices/{d['id']}", headers=H(OTHER)).status_code == 404
    assert client.delete(f"/api/chrome/devices/{d['id']}", headers=H(USER)).status_code == 200


def test_password_login_cannot_pair(client):
    r = client.post("/api/chrome/devices", json={"name": "x"}, headers=password_login(client))
    assert r.status_code == 400


def frames(ws):
    """Everything the server sends until it closes: parsed messages, then ("close", code)."""
    out = []
    while True:
        m = ws.receive()
        if m["type"] == "websocket.close":
            return out + [("close", m.get("code"))]
        out.append(json.loads(m["text"]))


def test_bad_key_says_why_then_closes_4401(client):
    # Render's proxy can drop the close frame, so the reason must also come as a plain message.
    with client.websocket_connect("/api/chrome/connect") as ws:
        ws.send_json({"type": "hello", "key": "bsmcr_wrong", "browser": "Chrome"})
        assert frames(ws) == [{"type": "bye", "reason": "bad_key"}, ("close", 4401)]


def test_no_hello_says_why_then_closes_1008(client, monkeypatch):
    monkeypatch.setattr(chrome_link, "HELLO_WAIT", 0.2)
    with client.websocket_connect("/api/chrome/connect") as ws:
        assert frames(ws) == [{"type": "bye", "reason": "no_hello"}, ("close", 1008)]


def test_second_chrome_with_same_key_replaces_first(client):
    d = client.post("/api/chrome/devices", json={"name": "Laptop"}, headers=H(USER)).json()
    with client.websocket_connect("/api/chrome/connect") as first:
        first.send_json({"type": "hello", "key": d["key"], "browser": "Chrome 130"})
        assert first.receive_json()["type"] == "welcome"
        with client.websocket_connect("/api/chrome/connect") as second:
            second.send_json({"type": "hello", "key": d["key"], "browser": "Chrome 131"})
            assert second.receive_json()["type"] == "welcome"
            assert first.receive_json() == {"type": "bye", "reason": "replaced"}


def test_chrome_logs_reach_the_server_log():
    import logging
    import app.main  # noqa: F401  (sets up logging)
    log = logging.getLogger("bsm.chrome")
    assert log.isEnabledFor(logging.INFO)
    handlers, lg = [], log
    while lg:
        handlers += lg.handlers
        lg = lg.parent if lg.propagate else None
    assert any(h.level <= logging.INFO for h in handlers)


def test_hello_registers_and_stop_is_remembered(client):
    d = client.post("/api/chrome/devices", json={"name": "Laptop"}, headers=H(USER)).json()
    with client.websocket_connect("/api/chrome/connect") as ws:
        ws.send_json({"type": "hello", "key": d["key"], "browser": "Chrome 130", "version": "1"})
        assert ws.receive_json() == {"type": "welcome", "name": "Laptop"}
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}
        assert d["id"] in chrome_link.LINKS
        ws.send_json({"type": "stopped", "session": "s123"})
        ws.send_json({"type": "ping"})
        ws.receive_json()
        assert "s123" in chrome_link.STOPPED
        listed = client.get("/api/chrome/devices", headers=H(USER)).json()
        assert listed[0]["online"] is True
    assert d["id"] not in chrome_link.LINKS


# ---- which tools, for whom ----------------------------------------------------------------

def test_tools_only_for_owner():
    online(USER)
    assert "chrome_start" in names(USER) and "chrome_final_click" in names(USER)
    assert names(OTHER) == [] and names("") == []
    by = {t.spec.name: t for t in chrome_link.agent_tools(USER)}
    assert all(t.claude_only and t.plugin == "chrome" for t in by.values())
    assert by["chrome_start"].needs_approval and by["chrome_start"].fixed_input
    assert by["chrome_final_click"].needs_approval and by["chrome_final_click"].fixed_input
    assert not by["chrome_click"].needs_approval


def test_type_without_ref_types_where_the_cursor_is(monkeypatch):
    """Google Sheets: the selected cell has the cursor, and no ref of its own."""
    sent = []

    async def fake(tool, args):
        sent.append((tool, args))
        return {"ok": True}

    monkeypatch.setattr(chrome_link, "_call_in_session", fake)
    asyncio.run(chrome_link._type({"text": "Qty 12"}))
    asyncio.run(chrome_link._type({"ref": "e7", "text": "Ram", "clear": True}))
    assert sent == [("type", {"ref": "", "text": "Qty 12", "clear": False}),
                    ("type", {"ref": "e7", "text": "Ram", "clear": True})]
    with pytest.raises(ToolInputError):
        asyncio.run(chrome_link._type({"ref": "x1", "text": "a"}))
    online(USER)
    spec = next(t.spec for t in chrome_link.agent_tools(USER) if t.spec.name == "chrome_type")
    assert spec.input_schema["required"] == ["text"]
    assert "Sheets" in spec.description


def test_chrome_off_by_default_and_switch_admin_only(client, monkeypatch):
    row = next(p for p in store.PLUGINS if p[0] == "chrome")
    assert row[5] == 0 and row[3] == "Browser"
    monkeypatch.setenv("ADMIN_EMAILS", OTHER)
    assert client.patch("/api/plugins/chrome", json={"enabled": True}, headers=H(USER)).status_code == 403
    assert client.patch("/api/plugins/chrome", json={"enabled": True}, headers=H(OTHER)).status_code == 200
    assert client.patch("/api/plugins/chrome", json={"enabled": False}, headers=H(OTHER)).status_code == 200


# ---- a Chrome session in a question ---------------------------------------------------------

def reply(text="", calls=()):
    return LLMResult(text=text, tool_calls=list(calls), usage=Usage(), stop="tool_use" if calls else "end", served_model="m")


class Fake:
    def __init__(self, replies):
        self.replies, self.seen = list(replies), []

    async def complete(self, model, system, messages, specs, effort="medium", computer=None):
        self.seen.append({"specs": [s.name for s in specs], "messages": list(messages), "system": system})
        return self.replies.pop(0)


@pytest.fixture
def agent(monkeypatch):
    state = {"approve": True, "providers": {}}

    async def classify(text, conv_id, chosen=False):
        return {"intent": "data", "complex": False, "by": "rules"}

    monkeypatch.setattr(router, "classify", classify)
    monkeypatch.setattr(router, "pick_model", lambda choice, route: (CLAUDE, "test"))
    monkeypatch.setattr(router, "next_model", lambda route, tried: None)
    monkeypatch.setattr(orchestrator, "get_provider", lambda name: state["providers"][name])
    monkeypatch.setattr(store, "month_spend_inr", lambda: 0)
    monkeypatch.setattr(store, "get_bot", lambda bot_id: {"id": "default", "name": "BSM Agent", "plugins": None})
    monkeypatch.setattr(store, "record_usage", lambda *a, **k: None)
    monkeypatch.setattr(store, "memory_texts", lambda: [])
    monkeypatch.setattr(store, "verified_queries", lambda: [])
    monkeypatch.setattr(tools, "enabled_tools", lambda plugins, email: chrome_link.agent_tools(email))
    yield state
    orchestrator.HISTORY.pop("chrome-test", None)


def run(state, email=USER, text="IndiaMART ke leads dekho", tab=None, person=None, auto=False):
    async def go():
        out = []
        async for ev in orchestrator.run("chrome-test", text, user_email=email, tab=tab, person=person, auto=auto):
            out.append(ev)
            if ev["type"] == "approval_required":
                orchestrator.resolve_approval(ev["approval_id"], "approve" if state["approve"] else "reject")
        return out
    return asyncio.run(go())


def answer(ev):
    return next((e["text"] for e in ev if e["type"] == "answer"), None)


def start(sites=("indiamart.com",)):
    return ToolCall("t1", "chrome_start", {"plan": "Leads dekhna", "sites": list(sites)})


def last_results(fake):
    return fake.seen[-1]["messages"][-1]


def results_of(ev):
    return [e for e in ev if e["type"] == "tool_result"]


def test_session_starts_after_approval_and_reads_as_data(agent):
    chrome = online(USER)
    claude = Fake([reply(calls=[start()]), reply(calls=[ToolCall("t2", "chrome_read", {})]), reply("3 leads mile.")])
    agent["providers"] = {"anthropic": claude}
    ev = run(agent)
    assert answer(ev) == "3 leads mile."
    assert [c[0] for c in chrome.calls] == ["start", "read"]
    assert chrome.calls[0][1]["sites"] == ["indiamart.com"]
    card = next(e for e in ev if e["type"] == "approval_required")
    assert "indiamart.com" in card["summary"] and "Leads dekhna" in card["summary"]
    read = json.dumps(results_of(ev)[-1]["result"])
    assert "hukm nahi" in read and "Ramesh" in read


def test_rejected_start_never_touches_chrome(agent):
    chrome = online(USER)
    agent["approve"] = False
    agent["providers"] = {"anthropic": Fake([reply(calls=[start()]), reply("Theek hai.")])}
    run(agent)
    assert chrome.calls == []


def test_tools_refused_without_session(agent):
    chrome = online(USER)
    agent["providers"] = {"anthropic": Fake([reply(calls=[ToolCall("t2", "chrome_read", {})]), reply("ok")])}
    ev = run(agent)
    assert chrome.calls == [] and results_of(ev)[0]["ok"] is False


def test_start_uses_only_own_chrome(agent):
    store.execute("INSERT INTO chrome_devices VALUES ('mine0001',%s,'Mine','xm',1.0,NULL,0) ON CONFLICT (id) DO NOTHING", (USER,))
    others = online(OTHER, "theirs01")
    agent["providers"] = {"anthropic": Fake([reply(calls=[start()]), reply("Extension band hai.")])}
    ev = run(agent)
    assert others.calls == []
    assert not any(e["type"] == "approval_required" for e in ev)  # offline: no card at all
    assert "extension" in json.dumps(results_of(ev)[0]).lower()


def test_open_refuses_unapproved_and_blocked_hosts(agent):
    chrome = online(USER)
    opens = [ToolCall(f"o{i}", "chrome_open", {"url": u}) for i, u in enumerate(
        ["https://seller.indiamart.com/leads", "https://www.hdfcbank.com", "https://bsm-ai-rho.vercel.app/chat",
         "https://example.com"])]
    agent["providers"] = {"anthropic": Fake([reply(calls=[start()]), reply(calls=opens), reply("ok")])}
    ev = run(agent)
    assert [c[1].get("url") for c in chrome.calls if c[0] == "open"] == ["https://seller.indiamart.com/leads"]
    assert [r["ok"] for r in results_of(ev)[1:]] == [True, False, False, False]


def test_blocked_site_in_start_gets_no_card(agent):
    chrome = online(USER)
    agent["providers"] = {"anthropic": Fake([reply(calls=[start(["hdfcbank.com"])]), reply("ok")])}
    ev = run(agent)
    assert chrome.calls == [] and not any(e["type"] == "approval_required" for e in ev)


def test_stopped_session_refuses_next_call(agent):
    chrome = online(USER)

    class StopAfterStart(Fake):
        async def complete(self, *a, **k):
            if len(self.seen) == 1:  # the person pressed Stop in Chrome after the session started
                chrome_link.STOPPED.add(chrome.calls[0][1]["session"])
            return await super().complete(*a, **k)

    agent["providers"] = {"anthropic": StopAfterStart([reply(calls=[start()]), reply(calls=[ToolCall("t2", "chrome_read", {})]),
                                                       reply("ruk gaya")])}
    ev = run(agent)
    assert [c[0] for c in chrome.calls] == ["start"]
    assert results_of(ev)[-1]["ok"] is False and "stop" in results_of(ev)[-1]["error"].lower()


def test_final_click_has_its_own_card(agent):
    chrome = online(USER)
    final = ToolCall("t3", "chrome_final_click", {"ref": "e7", "button_text": "Send", "what": "Ramesh ko reply jayega"})
    agent["providers"] = {"anthropic": Fake([reply(calls=[start()]), reply(calls=[final]), reply("bhej diya")])}
    ev = run(agent)
    cards = [e for e in ev if e["type"] == "approval_required"]
    assert len(cards) == 2 and "Send" in cards[1]["summary"] and "Ramesh" in cards[1]["summary"]
    assert chrome.calls[-1] == ("final_click", {"session": chrome.calls[0][1]["session"], "ref": "e7", "button_text": "Send"})


def test_screenshot_reaches_model_as_image(agent):
    online(USER)
    claude = Fake([reply(calls=[start()]), reply(calls=[ToolCall("t2", "chrome_screenshot", {})]), reply("dikh gaya")])
    agent["providers"] = {"anthropic": claude}
    ev = run(agent)
    tool_msg = claude.seen[-1]["messages"][-1]
    content = tool_msg["results"][-1]["content"]
    assert isinstance(content, list) and content[0]["type"] == "image" and content[0]["source"]["data"] == IMG
    assert IMG not in json.dumps(results_of(ev)[-1])  # the saved step has no picture
    assert any(e["type"] == "screen" and e["pc"] == "Chrome" for e in ev)


def test_session_uses_screen_limits(agent, monkeypatch):
    online(USER)
    monkeypatch.setattr(orchestrator, "MAX_STEPS", 2)
    reads = [reply(calls=[ToolCall(f"r{i}", "chrome_read", {})]) for i in range(3)]
    agent["providers"] = {"anthropic": Fake([reply(calls=[start()]), *reads, reply("ho gaya")])}
    assert answer(run(agent)) == "ho gaya"


def test_helpers():
    assert chrome_link.hosts(["https://www.IndiaMART.com/x", "gst.gov.in", "", "not a site"]) == ["indiamart.com", "gst.gov.in"]
    assert chrome_link.allowed("seller.indiamart.com", ["indiamart.com"])
    assert not chrome_link.allowed("indiamart.com.evil.io", ["indiamart.com"])
    assert chrome_link.blocked("netbanking.hdfcbank.com") and chrome_link.blocked("bsm-ai.onrender.com")
    assert not chrome_link.blocked("indiamart.com")
    with pytest.raises(ToolInputError):
        asyncio.run(chrome_link._call_in_session("read", {}))


# ---- the side panel's open tab ---------------------------------------------------------

TAB = {"id": 5, "url": "https://seller.indiamart.com/leads", "title": "Yarn leads"}


def test_clean_tab_keeps_web_pages_and_drops_blocked():
    assert chrome_link.clean_tab(TAB) == TAB
    assert chrome_link.clean_tab({"id": 5, "url": "https://www.hdfcbank.com/", "title": "Bank"}) is None
    assert chrome_link.clean_tab({"id": 5, "url": "chrome://settings", "title": ""}) is None
    assert chrome_link.clean_tab({"id": 5, "url": "https://bsm-ai-rho.vercel.app/", "title": "BSM AI"}) is None
    assert chrome_link.clean_tab(None) is None
    long = chrome_link.clean_tab({"id": 5, "url": "https://a.com/" + "x" * 900, "title": "t" * 900})
    assert len(long["url"]) == 500 and len(long["title"]) == 300


def test_tab_prompt_names_the_open_page():
    text = chrome_link.tab_prompt(chrome_link.new_session(TAB))
    assert "seller.indiamart.com/leads" in text and "Yarn leads" in text and "chrome_start" in text
    assert chrome_link.tab_prompt(chrome_link.new_session()) == ""
    assert chrome_link.tab_prompt(chrome_link.new_session({"id": 5, "url": "https://hdfcbank.com/", "title": "B"})) == ""


def test_model_hears_about_the_panel_tab(agent):
    online(USER)
    claude = Fake([reply("Theek hai.")])
    agent["providers"] = {"anthropic": claude}
    run(agent, tab=TAB)
    assert "seller.indiamart.com/leads" in claude.seen[0]["messages"][-1]["note"]
    claude = Fake([reply("Theek hai.")])
    agent["providers"] = {"anthropic": claude}
    run(agent)
    assert claude.seen[0]["messages"][-1]["note"] == ""  # asked without the panel: the page is no longer open
    assert "seller.indiamart.com" not in claude.seen[0]["system"]


def test_chat_passes_panel_tab_to_the_run(client, monkeypatch):
    seen = []

    async def fake_run(*args, **kwargs):
        seen.append(kwargs.get("tab"))
        yield {"type": "answer", "text": "ok"}
        yield {"type": "done"}

    monkeypatch.setattr(orchestrator, "run", fake_run)
    client.post("/api/chat", json={"message": "is page pe kya hai", "tab": TAB}, headers=H(USER)).read()
    client.post("/api/chat", json={"message": "hyy"}, headers=H(USER)).read()
    assert seen == [TAB, None]


def test_start_uses_open_tab_when_its_site_is_approved(agent):
    chrome = online(USER)
    agent["providers"] = {"anthropic": Fake([reply(calls=[start()]), reply("Ho gaya.")])}
    ev = run(agent, tab=TAB)
    assert chrome.calls[0][0] == "start" and chrome.calls[0][1]["tab"] == 5
    card = next(e for e in ev if e["type"] == "approval_required")
    assert "your open tab" in card["summary"] and "seller.indiamart.com" in card["summary"]


def test_start_keeps_open_tab_when_the_model_names_another_site(agent):
    # Asked from the side panel, the person's tab is always part of the work (and on the card); another site the
    # model names is added, and the extension opens it in a BSM AI tab, never in the person's own tab.
    chrome = online(USER)
    agent["providers"] = {"anthropic": Fake([reply(calls=[start(("wikipedia.org",))]), reply("Ho gaya.")])}
    ev = run(agent, tab=TAB)
    assert chrome.calls[0][1]["tab"] == 5
    assert chrome.calls[0][1]["sites"] == ["wikipedia.org", "seller.indiamart.com"]
    card = next(e for e in ev if e["type"] == "approval_required")
    assert "your open tab (seller.indiamart.com)" in card["summary"] and "wikipedia.org" in card["summary"]


SHEET_TAB = {"id": 9, "url": "https://docs.google.com/spreadsheets/d/SAMPLE/edit#gid=0", "title": "Sample orders"}


@pytest.mark.parametrize("named", ["sheets.google.com", "Google Sheets", "spreadsheets.google.com"])
def test_sheet_in_the_panel_is_used_whatever_the_model_calls_it(agent, named):
    # The bug: the model wrote sheets.google.com, the open sheet (docs.google.com) was dropped, chrome_read said
    # "open a site with chrome_open first" and the model opened another sheet.
    chrome = online(USER)
    agent["providers"] = {"anthropic": Fake([reply(calls=[start((named,))]), reply("Ho gaya.")])}
    ev = run(agent, text="is sheet mein naya order daalo", tab=SHEET_TAB)
    assert chrome.calls[0][1]["tab"] == 9 and "docs.google.com" in chrome.calls[0][1]["sites"]
    card = next(e for e in ev if e["type"] == "approval_required")
    assert "your open tab (docs.google.com)" in card["summary"]


def test_without_the_panel_only_the_named_sites(agent):
    chrome = online(USER)
    agent["providers"] = {"anthropic": Fake([reply(calls=[start()]), reply("Ho gaya.")])}
    run(agent)
    assert chrome.calls[0][1]["sites"] == ["indiamart.com"] and "tab" not in chrome.calls[0][1]


# ---- no Chrome tools in the side panel: the model hears why, so the person learns what to fix --------------

CHROME_PERSON = access.Person(USER, modules={"chat": "view", "chrome": "view"})


def chrome_switch(on: bool) -> bool:
    """Sets the admin's Chrome control switch; returns what it was."""
    was = bool(store.rows("SELECT enabled FROM plugins WHERE id='chrome'")[0]["enabled"])
    store.execute("UPDATE plugins SET enabled=%s WHERE id='chrome'", (1 if on else 0,))
    return was


def test_why_off_names_the_first_thing_to_fix():
    online(USER)
    was = chrome_switch(False)
    try:
        assert chrome_link.why_off(USER, CHROME_PERSON, None) == chrome_link.OFF_SWITCH
        chrome_switch(True)
        assert chrome_link.why_off(USER, CHROME_PERSON, ["warehouse"]) == chrome_link.OFF_BOT
        assert chrome_link.why_off(USER, access.Person(USER, modules={"chat": "view"}), None) == chrome_link.OFF_ACCESS
        assert chrome_link.why_off("", access.FULL, None) == chrome_link.OFF_GOOGLE  # the setup password
        assert chrome_link.why_off(OTHER, access.Person(OTHER, admin=True), None) == chrome_link.OFF_KEY
        assert "Connect this Chrome" in chrome_link.OFF_KEY  # the panel's button, not a key copied by hand
        assert chrome_link.why_off(USER, CHROME_PERSON, None) == ""
        assert chrome_link.why_off(USER, CHROME_PERSON, ["chrome"]) == ""
    finally:
        chrome_switch(was)


def test_panel_without_chrome_tools_tells_the_model_why(agent, monkeypatch):
    monkeypatch.setattr(tools, "enabled_tools", lambda plugins, email: [])
    monkeypatch.setattr(chrome_link, "why_off", lambda email, who, plugins: chrome_link.OFF_SWITCH)
    claude = Fake([reply("Chrome control is off.")])
    agent["providers"] = {"anthropic": claude}
    run(agent, tab=TAB)
    assert chrome_link.OFF_SWITCH in claude.seen[0]["messages"][-1]["note"]
    claude = Fake([reply("ok")])
    agent["providers"] = {"anthropic": claude}
    run(agent)  # not from the side panel: nothing about Chrome
    assert claude.seen[0]["messages"][-1]["note"] == ""


def test_other_model_hears_chrome_needs_claude(agent, monkeypatch):
    online(USER)
    other_model = {**CLAUDE, "id": "gemini-x", "label": "Gemini X", "provider": "gemini"}
    monkeypatch.setattr(router, "pick_model", lambda choice, route: (other_model, "test"))
    other = Fake([reply("ok")])
    agent["providers"] = {"gemini": other}
    run(agent, tab=TAB)
    seen = other.seen[0]
    assert not any(name.startswith("chrome_") for name in seen["specs"])
    assert chrome_link.NEEDS_CLAUDE in seen["system"]
    assert "Office PC" not in seen["system"]  # only Chrome tools were hidden


# ---- Auto mode and new sites (Claude-in-Chrome style control) ----------------------------------

AUTO_PERSON = access.Person(USER, modules={"chat": "view", "chrome": "view", "auto_mode": "view"})
ASK_PERSON = access.Person(USER, modules={"chat": "view", "chrome": "view"})


def opener(i, url):
    return ToolCall(f"o{i}", "chrome_open", {"url": url})


def test_star_allows_every_site_but_blocked_ones():
    assert chrome_link.allowed("wikipedia.org", ["*"]) and chrome_link.allowed("docs.google.com", ["*"])
    assert not chrome_link.allowed("hdfcbank.com", ["*"]) and not chrome_link.allowed("netbanking.hdfcbank.com", ["*"])


def test_auto_mode_starts_without_a_card_and_may_open_any_site(agent):
    chrome = online(USER)
    agent["providers"] = {"anthropic": Fake([reply(calls=[start()]), reply(calls=[opener(1, "https://en.wikipedia.org/wiki/Silk")]),
                                             reply("Ho gaya.")])}
    ev = run(agent, person=AUTO_PERSON, auto=True)
    assert not any(e["type"] == "approval_required" for e in ev)
    auto = next(e for e in ev if e["type"] == "auto_approved")
    assert auto["tool"] == "chrome_start" and "any site" in auto["summary"]
    assert chrome.calls[0] == ("start", {"session": chrome.calls[0][1]["session"], "sites": ["*"]})
    assert chrome.calls[1][0] == "open"


def test_auto_mode_still_refuses_blocked_sites_and_keeps_final_click_cards(agent):
    chrome = online(USER)
    final = ToolCall("f1", "chrome_final_click", {"ref": "e1", "button_text": "Send", "what": "Message bhejna"})
    agent["providers"] = {"anthropic": Fake([reply(calls=[start()]), reply(calls=[opener(1, "https://www.hdfcbank.com/")]),
                                             reply(calls=[final]), reply("Ho gaya.")])}
    ev = run(agent, person=AUTO_PERSON, auto=True)
    assert [c[0] for c in chrome.calls] == ["start", "final_click"]  # the bank was never opened
    cards = [e for e in ev if e["type"] == "approval_required"]
    assert [c["tool"] for c in cards] == ["chrome_final_click"]


def test_auto_without_the_auto_module_still_asks(agent):
    # The chat reads access again before each tool, so the saved access is what counts.
    chrome = online(USER)
    give_access([USER], modules={"chat": "view", "chrome": "view"})
    try:
        agent["providers"] = {"anthropic": Fake([reply(calls=[start()]), reply("Ho gaya.")])}
        ev = run(agent, person=ASK_PERSON, auto=True)
    finally:
        give_access([USER])
    assert [e["tool"] for e in ev if e["type"] == "approval_required"] == ["chrome_start"]
    assert chrome.calls[0][1]["sites"] == ["indiamart.com"]


def test_new_site_mid_task_gets_its_own_card(agent):
    chrome = online(USER)
    allow = ToolCall("a1", "chrome_allow_site", {"site": "wikipedia.org", "why": "Silk ki jaankari"})
    agent["providers"] = {"anthropic": Fake([reply(calls=[start()]), reply(calls=[allow]),
                                             reply(calls=[opener(1, "https://en.wikipedia.org/wiki/Silk")]), reply("Ho gaya.")])}
    ev = run(agent, person=ASK_PERSON)
    cards = [e for e in ev if e["type"] == "approval_required"]
    assert [c["tool"] for c in cards] == ["chrome_start", "chrome_allow_site"]
    assert "wikipedia.org" in cards[1]["summary"] and "Silk ki jaankari" in cards[1]["summary"]
    assert [c[0] for c in chrome.calls] == ["start", "add_sites", "open"]
    assert chrome.calls[1][1]["sites"] == ["indiamart.com", "wikipedia.org"]


def test_blocked_site_never_gets_a_card(agent):
    chrome = online(USER)
    allow = ToolCall("a1", "chrome_allow_site", {"site": "paytm.com", "why": "x"})
    agent["providers"] = {"anthropic": Fake([reply(calls=[start()]), reply(calls=[allow]), reply("Ho gaya.")])}
    ev = run(agent, person=ASK_PERSON)
    assert [e["tool"] for e in ev if e["type"] == "approval_required"] == ["chrome_start"]
    assert [c[0] for c in chrome.calls] == ["start"]


def test_unapproved_site_tells_the_model_to_ask_for_it(agent):
    online(USER)
    agent["providers"] = {"anthropic": Fake([reply(calls=[start()]), reply(calls=[opener(1, "https://en.wikipedia.org/")]),
                                             reply("Ho gaya.")])}
    ev = run(agent, person=ASK_PERSON)
    assert "chrome_allow_site" in json.dumps(results_of(ev)[-1])


# ---- tabs ------------------------------------------------------------------------------------

def tab_call(i, name, args=None):
    return ToolCall(f"tb{i}", name, args or {})


def test_tab_tools_are_offered():
    online(USER)
    assert {"chrome_tabs", "chrome_new_tab", "chrome_switch_tab", "chrome_close_tab", "chrome_back",
            "chrome_forward"} <= set(names(USER))


def test_tab_list_hides_banks_and_browser_pages(agent):
    chrome = online(USER)
    agent["providers"] = {"anthropic": Fake([reply(calls=[start()]), reply(calls=[tab_call(1, "chrome_tabs")]), reply("ok")])}
    ev = run(agent, person=ASK_PERSON)
    listed = results_of(ev)[-1]["result"]["tabs"]
    assert listed[0] == {"tab_id": 5, "title": "Yarn leads", "url": "https://seller.indiamart.com/leads", "active": True,
                         "current": True, "opened_by_bsm": True}
    assert listed[1] == {"tab_id": 6, "hidden": "bank, payment, account or browser page"}
    assert listed[2] == {"tab_id": 7, "hidden": "bank, payment, account or browser page"}
    assert len(listed) == 3 and "hdfcbank" not in json.dumps(listed)
    assert chrome.calls[-1][0] == "tabs"


def test_new_tab_only_on_allowed_sites(agent):
    chrome = online(USER)
    agent["providers"] = {"anthropic": Fake([reply(calls=[start()]), reply(calls=[
        tab_call(1, "chrome_new_tab", {"url": "https://www.indiamart.com/search?q=yarn"}),
        tab_call(2, "chrome_new_tab", {"url": "https://en.wikipedia.org/"}),
        tab_call(3, "chrome_new_tab", {"url": "https://www.paytm.com/"})]), reply("ok")])}
    run(agent, person=ASK_PERSON)
    assert [c for c in chrome.calls if c[0] == "new_tab"] == [
        ("new_tab", {"session": chrome.calls[0][1]["session"], "url": "https://www.indiamart.com/search?q=yarn"})]


def test_switch_close_back_forward_reach_the_extension(agent):
    chrome = online(USER)
    agent["providers"] = {"anthropic": Fake([reply(calls=[start()]), reply(calls=[
        tab_call(1, "chrome_switch_tab", {"tab_id": 5}), tab_call(2, "chrome_close_tab", {"tab_id": 8}),
        tab_call(3, "chrome_back"), tab_call(4, "chrome_forward"), tab_call(5, "chrome_switch_tab", {"tab_id": "abc"})]),
        reply("ok")])}
    ev = run(agent, person=ASK_PERSON)
    sent = [(c[0], {k: v for k, v in c[1].items() if k != "session"}) for c in chrome.calls[1:]]
    assert sent == [("switch_tab", {"tab": 5}), ("close_tab", {"tab": 8}), ("back", {}), ("forward", {})]
    assert results_of(ev)[1]["result"]["note"] == chrome_link.DATA_NOTE  # the switched-to page comes back as data
    assert results_of(ev)[-1]["ok"] is False  # tab_id must be a number


# ---- pointer: click, hover and drag at a point of the last screenshot --------------------------

def test_pointer_tools_send_points_of_the_screenshot(agent):
    chrome = online(USER)
    agent["providers"] = {"anthropic": Fake([reply(calls=[start()]), reply(calls=[
        tab_call(1, "chrome_click_at", {"x": 640, "y": 360}),
        tab_call(2, "chrome_click_at", {"x": 10, "y": 20, "double": True}),
        tab_call(3, "chrome_hover", {"x": 5, "y": 6}),
        tab_call(4, "chrome_drag", {"from_x": 1, "from_y": 2, "to_x": 300, "to_y": 400}),
        tab_call(5, "chrome_click_at", {"x": -1, "y": 20}),
        tab_call(6, "chrome_click_at", {"x": "10", "y": 20}),
        tab_call(7, "chrome_drag", {"from_x": 1, "from_y": 2, "to_x": 300})]), reply("ok")])}
    ev = run(agent, person=ASK_PERSON)
    sent = [(c[0], {k: v for k, v in c[1].items() if k != "session"}) for c in chrome.calls[1:]]
    assert sent == [("click_at", {"x": 640, "y": 360, "double": False}), ("click_at", {"x": 10, "y": 20, "double": True}),
                    ("hover", {"x": 5, "y": 6}), ("drag", {"from_x": 1, "from_y": 2, "to_x": 300, "to_y": 400})]
    assert [r["ok"] for r in results_of(ev)[-3:]] == [False, False, False]


def test_pointer_tools_need_no_card_and_are_offered():
    online(USER)
    tools_by_name = {t.spec.name: t for t in chrome_link.agent_tools(USER)}
    for name in ("chrome_click_at", "chrome_hover", "chrome_drag"):
        assert not tools_by_name[name].needs_approval
    assert "chrome_final_click" in tools_by_name["chrome_click_at"].spec.description
