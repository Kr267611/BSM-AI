"""Phone control: each person pairs their own Android phone; BSM AI opens apps, chats and the call screen on it."""

import base64
import hashlib
import uuid

import pytest

from app import access, auth, office_pc, pc_link, store, tools

pytestmark = pytest.mark.db

A = "ramesh@bhaskarsilkmills.in"
B = "suresh@bhaskarsilkmills.in"
BOSS = "boss@bhaskarsilkmills.in"


def H(email):
    return {"authorization": "Bearer " + auth.make_token(email)[0]}


@pytest.fixture(autouse=True)
def forget_test_devices(client):  # client: app start-up makes the tables
    before = {r["id"] for r in store.rows("SELECT id FROM pc_devices")}
    yield
    for r in store.rows("SELECT id FROM pc_devices"):
        if r["id"] not in before:
            office_pc.LINKS.pop(r["id"], None)
            store.execute("DELETE FROM pc_devices WHERE id=%s", (r["id"],))
    store.execute("UPDATE plugins SET enabled=0 WHERE id='phone'")
    store.execute("DELETE FROM pc_links")


# ---- device kind, module and connector -----------------------------------------------------

def test_phone_module_and_connector_are_off_by_default(client, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", BOSS)
    assert access.MODULES["phone"] == access.ON_OFF
    row = next(p for p in store.PLUGINS if p[0] == "phone")
    assert row[1] == "Phone control" and row[5] == 0
    modules = {m["key"]: m["label"] for m in client.get("/api/access", headers=H(BOSS)).json()["modules"]}
    assert modules["phone"] == "Phone control"


def test_device_kind_defaults_to_pc_and_phones_say_so(client):
    pc = office_pc.create_device("Ramesh ka PC", owner=A)
    phone = office_pc.create_device("Ramesh's phone (Pixel 8)", owner=A, kind="phone")
    kinds = {d["id"]: d["kind"] for d in office_pc.list_devices(A)}
    assert kinds[pc["id"]] == "pc" and kinds[phone["id"]] == "phone"
    assert office_pc.kind_of(office_pc.device_for_key(phone["key"])) == "phone"
    assert office_pc.kind_of({"id": "x"}) == "pc"


def test_only_pc_or_phone_kinds(client):
    with pytest.raises(ValueError):
        office_pc.create_device("Tablet", owner=A, kind="tablet")


def test_phone_tools_belong_to_the_phone_module():
    t = tools.Tool(tools.ToolSpec("pc_x__open_app", "d", {"type": "object"}), run=None, plugin="phone")
    assert tools.module_for(t) == ("phone", access.VIEW)


# ---- phone tools come from the server's table ------------------------------------------------

def tool(name, ro=True):
    return {"name": name, "description": "the phone's own words", "read_only": ro,
            "input_schema": {"type": "object", "properties": {"x": {"type": "string"}}}}


def phone_online(device_id, owner, tools_, screen=None, name="Ramesh's phone"):
    office_pc.LINKS[device_id] = office_pc.Link(
        None, {"id": device_id, "name": name, "user_email": owner, "kind": "phone"}, "Pixel 8", tools_, screen)


def phone_tools(email, device_id, plugin_on=True):
    store.execute("UPDATE plugins SET enabled=%s WHERE id='phone'", (1 if plugin_on else 0,))
    return {t.spec.name: t for t in tools.enabled_tools(None, email) if t.spec.name.startswith(f"pc_{device_id}__")}


def test_phone_tools_come_from_the_server_table(client):
    p = office_pc.create_device("Ramesh's phone", owner=A, kind="phone")
    phone_online(p["id"], A, [tool("open_app"), tool("open_url", ro=True), tool("wipe_phone")])
    got = phone_tools(A, p["id"])
    assert set(got) == {f"pc_{p['id']}__open_app", f"pc_{p['id']}__open_url"}
    url, app = got[f"pc_{p['id']}__open_url"], got[f"pc_{p['id']}__open_app"]
    assert url.needs_approval and url.fixed_input and not app.needs_approval  # the phone said open_url was read-only
    assert all(t.plugin == "phone" and t.claude_only and t.auto is None for t in got.values())
    assert app.spec.description.startswith("[Aapka phone: Ramesh's phone]")
    assert "the phone's own words" not in app.spec.description
    assert app.spec.input_schema == office_pc.PHONE_TOOLS["open_app"][1]


def test_every_phone_tool_has_the_cards_the_design_names():
    cards = {name: card for name, (_, _, card) in office_pc.PHONE_TOOLS.items()}
    assert cards == {"list_apps": False, "find_contact": False, "open_app": False, "open_whatsapp": False,
                     "open_dialer": False, "open_map": True, "open_url": True, "send_whatsapp": True,
                     "screen_start": True, "screen_read": False, "screen_tap": False, "screen_type": False,
                     "screen_swipe": False, "screen_key": False, "screen_shot": False, "screen_final_tap": True}


def test_a_message_by_name_goes_through_find_contact():
    # "Ramesh ko hi bhejo": the AI finds the number in the phone's contacts, then opens the chat with the text typed.
    _, find, _ = office_pc.PHONE_TOOLS["find_contact"]
    assert find["required"] == ["query"]
    whatsapp_words, whatsapp, _ = office_pc.PHONE_TOOLS["open_whatsapp"]
    assert "number" not in whatsapp.get("required", [])  # no number: WhatsApp's own "Send to" list, the person picks
    assert set(whatsapp["properties"]) == {"number", "text"}
    assert "find_contact" in whatsapp_words and "find_contact" in office_pc.PHONE_TOOLS["open_dialer"][0]


def test_phone_tools_only_in_owner_chat(client):
    p = office_pc.create_device("Ramesh's phone", owner=A, kind="phone")
    phone_online(p["id"], A, [tool("open_app"), tool("open_dialer")])
    assert len(phone_tools(A, p["id"])) == 2
    assert phone_tools(B, p["id"]) == {}


def test_phone_switch_off_hides_phone_tools(client):
    p = office_pc.create_device("Ramesh's phone", owner=A, kind="phone")
    phone_online(p["id"], A, [tool("open_app")])
    assert phone_tools(A, p["id"], plugin_on=False) == {}


SCREEN = {"width": 576, "height": 1280, "off": []}
NEW = ["send_whatsapp", "screen_start", "screen_read", "screen_tap", "screen_type", "screen_swipe", "screen_key",
       "screen_shot", "screen_final_tap"]


def test_screen_tools_need_the_screen_switch(client):
    p = office_pc.create_device("Ramesh's phone", owner=A, kind="phone")
    phone_online(p["id"], A, [tool(n) for n in NEW], screen=dict(SCREEN))
    got = phone_tools(A, p["id"])
    assert set(got) == {f"pc_{p['id']}__send_whatsapp"}  # switch off: only the WhatsApp shortcut
    office_pc.set_screen(p["id"], True)
    got = phone_tools(A, p["id"])
    assert set(got) == {f"pc_{p['id']}__{n}" for n in NEW}
    assert all(t.claude_only and t.plugin == "phone" for t in got.values())
    assert {n for n, t in got.items() if t.auto is not None} == {f"pc_{p['id']}__send_whatsapp"}
    assert f"pc_{p['id']}__screen_control" not in got  # the PC computer toolset never reaches a phone


def test_auto_mode_sends_a_whatsapp_message_without_a_card(client):
    # The owner chose Auto: one WhatsApp message from their own phone goes without a card. Screen control and its
    # final taps still ask.
    p = office_pc.create_device("Ramesh's phone", owner=A, kind="phone")
    office_pc.set_screen(p["id"], True)
    phone_online(p["id"], A, [tool(n) for n in NEW], screen=dict(SCREEN))
    got = phone_tools(A, p["id"])
    send = got[f"pc_{p['id']}__send_whatsapp"]
    assert send.needs_approval and send.auto({"number": "98765 43210", "text": "hi", "name": "Ramesh"}) is True
    assert got[f"pc_{p['id']}__screen_start"].auto is None
    assert got[f"pc_{p['id']}__screen_final_tap"].auto is None


def test_screen_tools_need_accessibility_on_the_phone(client):
    p = office_pc.create_device("Ramesh's phone", owner=A, kind="phone")
    office_pc.set_screen(p["id"], True)
    phone_online(p["id"], A, [tool(n) for n in NEW], screen=None)  # no screen in the hello: Accessibility is off
    assert set(phone_tools(A, p["id"])) == {f"pc_{p['id']}__send_whatsapp"}


def test_send_whatsapp_is_the_way_to_send_a_message():
    words, schema, card = office_pc.PHONE_TOOLS["send_whatsapp"]
    assert card and schema["required"] == ["number", "text"] and set(schema["properties"]) == {"number", "text", "name"}
    assert "find_contact" in words
    assert "send_whatsapp" in office_pc.PHONE_TOOLS["open_whatsapp"][0]  # open_whatsapp says when to use the other


def test_screen_tool_schemas():
    t = office_pc.PHONE_TOOLS
    assert t["screen_start"][1]["required"] == ["plan"]
    assert t["screen_final_tap"][1]["required"] == ["ref", "button_text", "what"]
    assert t["screen_swipe"][1]["properties"]["direction"]["enum"] == ["up", "down", "left", "right"]
    assert t["screen_key"][1]["properties"]["key"]["enum"] == ["Back", "Home", "Recents", "Enter"]
    assert set(t["screen_tap"][1]["properties"]) == {"ref", "x", "y"}
    assert t["screen_type"][1]["required"] == ["text"]


def test_person_without_phone_access_is_refused(client):
    p = office_pc.create_device("Ramesh's phone", owner=A, kind="phone")
    phone_online(p["id"], A, [tool("open_app")])
    t = phone_tools(A, p["id"])[f"pc_{p['id']}__open_app"]
    without = access.Person(A, False, {"chat": access.VIEW, "computer": access.VIEW}, ())
    with_phone = access.Person(A, False, {"chat": access.VIEW, "phone": access.VIEW}, ())
    assert tools.refusal(t, {}, without) and tools.refusal(t, {}, with_phone) is None


# ---- pairing a phone, and the app version ---------------------------------------------------

VERIFIER = "p" * 64
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")


def link(client, email=A, **extra):
    r = client.post("/api/pc/link", json={"challenge": CHALLENGE, "pc": "Pixel 8", **extra}, headers=H(email))
    assert r.status_code == 200, r.text
    return client.post("/api/pc/link/exchange", json={"code": r.json()["code"], "verifier": VERIFIER})


def device(device_id):
    return store.rows("SELECT name, kind, user_email FROM pc_devices WHERE id=%s", (device_id,))[0]


def test_phone_link_makes_a_phone_device(client):
    r = link(client, kind="phone")
    assert r.status_code == 200, r.text
    assert device(r.json()["device_id"]) == {"name": "Ramesh's phone (Pixel 8)", "kind": "phone", "user_email": A}


def test_pc_link_is_unchanged(client):
    r = link(client)
    assert r.status_code == 200, r.text
    assert device(r.json()["device_id"]) == {"name": "Ramesh's PC (Pixel 8)", "kind": "pc", "user_email": A}


@pytest.fixture
def staff_with_computer_only(client, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", BOSS)
    email = f"p{uuid.uuid4().hex[:8]}@bhaskarsilkmills.in"
    access.create(email, "Ramesh", {"chat": "view", "computer": "view"}, [], BOSS)
    yield email
    store.execute("DELETE FROM accounts WHERE email=%s", (email,))


def test_phone_link_needs_phone_access_not_computer(client, staff_with_computer_only):
    assert link(client, staff_with_computer_only, kind="phone").status_code == 403
    assert link(client, staff_with_computer_only).status_code == 200  # the same person may still pair a PC


def test_link_kind_must_be_pc_or_phone(client):
    r = client.post("/api/pc/link", json={"challenge": CHALLENGE, "pc": "X", "kind": "tablet"}, headers=H(A))
    assert r.status_code == 422


def test_phone_version_names_the_exact_release(client):
    r = client.get("/api/phone/version")  # no sign-in: the app asks before anyone is signed in
    assert r.status_code == 200
    out = r.json()
    assert out["version"] == pc_link.PHONE_VERSION
    assert out["url"] == f"https://github.com/Kr267611/BSM-AI/releases/download/android-v{out['version']}/BSM-AI.apk"
    assert out["sha256_url"] == out["url"] + ".sha256"
    assert client.get("/api/desktop/version").json()["url"].endswith("/releases/latest/download/BSM-AI-Setup.exe")


@pytest.fixture
def staff_with_phone_only(client, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", BOSS)
    email = f"p{uuid.uuid4().hex[:8]}@bhaskarsilkmills.in"
    access.create(email, "Ramesh", {"chat": "view", "phone": "view"}, [], BOSS)
    yield email
    store.execute("DELETE FROM accounts WHERE email=%s", (email,))


def test_phone_only_staff_pair_list_switch_and_remove_their_phone(client, staff_with_phone_only):
    who = staff_with_phone_only
    r = link(client, who, kind="phone")
    assert r.status_code == 200, r.text
    pid = r.json()["device_id"]
    assert [d["id"] for d in client.get("/api/pc/devices", headers=H(who)).json()] == [pid]
    assert client.put(f"/api/pc/devices/{pid}/screen", json={"enabled": True}, headers=H(who)).status_code == 200
    assert office_pc.screen_switch(pid)
    assert client.get("/api/plugins", headers=H(who)).status_code == 200  # the Connectors page with the phone panel
    assert client.delete(f"/api/pc/devices/{pid}", headers=H(who)).status_code == 200


def test_phone_version_is_0_2_0(client):
    assert client.get("/api/phone/version").json()["version"] == "0.2.0"
