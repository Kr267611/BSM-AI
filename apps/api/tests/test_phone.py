"""Phone control: each person pairs their own Android phone; BSM AI opens apps, chats and the call screen on it."""

import pytest

from app import access, auth, office_pc, store, tools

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
