"""Computer control for every staff member: each person pairs and uses only their own PC."""

import pytest

from app import access, auth, office_pc, orchestrator, store, tools

pytestmark = pytest.mark.db

A = "ramesh@bhaskarsilkmills.in"
B = "suresh@bhaskarsilkmills.in"
BOSS = "boss@bhaskarsilkmills.in"
SCREEN = {"width": 1280, "height": 720, "off": []}


def H(email):
    return {"authorization": "Bearer " + auth.make_token(email)[0]}


def password_login(client):
    return {"authorization": "Bearer " + client.post("/api/login", json={"password": "test-password"}).json()["token"]}


@pytest.fixture(autouse=True)
def forget_test_devices(client):  # client: app start-up makes the tables
    before = {r["id"] for r in store.rows("SELECT id FROM pc_devices")}
    yield
    for r in store.rows("SELECT id FROM pc_devices"):
        if r["id"] not in before:
            office_pc.LINKS.pop(r["id"], None)
            store.execute("DELETE FROM plugins WHERE id=%s", (f"pc_{r['id']}",))
            store.execute("DELETE FROM pc_devices WHERE id=%s", (r["id"],))
    store.execute("UPDATE plugins SET enabled=0 WHERE id='computer'")


def pair(client, email, name="Mera PC"):
    r = client.post("/api/pc/mine", json={"name": name}, headers=H(email))
    assert r.status_code == 200, r.text
    return r.json()


def online(device_id, owner=None, name="PC"):
    """A connected PC with file tools and screen control in its config."""
    tools_ = [{"name": "list_files", "description": "Files", "read_only": True,
               "input_schema": {"type": "object", "properties": {}}}]
    office_pc.LINKS[device_id] = office_pc.Link(None, {"id": device_id, "name": name, "user_email": owner},
                                                "WIN-PC", tools_, dict(SCREEN))


def names(email, plugin_on=True):
    store.execute("UPDATE plugins SET enabled=%s WHERE id='computer'", (1 if plugin_on else 0,))
    return {t.spec.name for t in tools.enabled_tools(None, email)}


# ---- pairing and lists ----------------------------------------------------------------------

def test_staff_pairs_own_pc_and_sees_only_it(client):
    a = pair(client, A, "Ramesh ka PC")
    b = pair(client, B, "Suresh ka PC")
    assert a["key"].startswith("bsmpc_") and a["name"] == "Ramesh ka PC"
    mine = client.get("/api/pc/devices", headers=H(A)).json()
    assert [d["id"] for d in mine] == [a["id"]]
    assert mine[0]["online"] is False and mine[0]["screen_enabled"] is True
    assert b["id"] not in [d["id"] for d in mine]
    assert not store.rows("SELECT 1 FROM plugins WHERE id=%s", (f"pc_{a['id']}",))  # no card for everyone
    assert office_pc.device_for_key(a["key"])["user_email"] == A


def test_password_login_cannot_pair_own_pc(client):
    assert client.post("/api/pc/mine", json={"name": "X"}, headers=password_login(client)).status_code == 400


def test_only_owner_or_admin_removes_or_switches(client, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", BOSS)
    a = pair(client, A)
    assert client.delete(f"/api/pc/devices/{a['id']}", headers=H(B)).status_code == 404
    assert client.put(f"/api/pc/devices/{a['id']}/screen", json={"enabled": False}, headers=H(B)).status_code == 404
    assert client.put(f"/api/pc/devices/{a['id']}/screen", json={"enabled": False}, headers=H(A)).status_code == 200
    assert office_pc.screen_switch(a["id"]) is False
    online(a["id"], A)
    assert client.delete(f"/api/pc/devices/{a['id']}", headers=H(BOSS)).status_code == 200
    assert office_pc.device_for_key(a["key"]) is None and a["id"] not in office_pc.LINKS


def test_owner_removes_own_pc(client):
    a = pair(client, A)
    assert client.delete(f"/api/pc/devices/{a['id']}", headers=H(A)).status_code == 200
    assert office_pc.device_for_key(a["key"]) is None


def test_staff_cannot_touch_company_pc(client, monkeypatch):
    company = office_pc.create_device("Accounts PC")
    monkeypatch.setenv("ADMIN_EMAILS", BOSS)
    assert company["id"] not in [d["id"] for d in client.get("/api/pc/devices", headers=H(A)).json()]
    assert client.delete(f"/api/pc/devices/{company['id']}", headers=H(A)).status_code == 404
    assert client.put(f"/api/pc/devices/{company['id']}/screen", json={"enabled": True}, headers=H(A)).status_code == 404
    assert client.post("/api/pc/devices", json={"name": "X"}, headers=H(A)).status_code == 403


def test_admin_lists_everyone_with_owner(client, monkeypatch):
    a = pair(client, A)
    company = office_pc.create_device("Accounts PC")
    monkeypatch.setenv("ADMIN_EMAILS", BOSS)
    rows = {d["id"]: d for d in client.get("/api/pc/devices", headers=H(BOSS)).json()}
    assert rows[a["id"]]["user_email"] == A and rows[company["id"]]["user_email"] is None


def test_password_admin_lists_everyone(client):
    a = pair(client, A)  # ADMIN_EMAILS empty: the password login is the admin
    assert a["id"] in [d["id"] for d in client.get("/api/pc/devices", headers=password_login(client)).json()]


def test_computer_switch_off_by_default_and_admin_only(client, monkeypatch):
    row = next(p for p in store.PLUGINS if p[0] == "computer")
    assert row[5] == 0 and row[1] == "Computer control"
    monkeypatch.setenv("ADMIN_EMAILS", BOSS)
    assert client.patch("/api/plugins/computer", json={"enabled": True}, headers=H(A)).status_code == 403
    assert client.patch("/api/plugins/computer", json={"enabled": True}, headers=H(BOSS)).status_code == 200


# ---- tools only for the owner ----------------------------------------------------------------

def test_personal_pc_tools_only_in_owner_chat(client):
    a = pair(client, A, "Ramesh ka PC")
    online(a["id"], A, "Ramesh ka PC")
    mine, theirs = names(A), names(B)
    assert {f"pc_{a['id']}__list_files", f"pc_{a['id']}__screen_control"} <= mine
    assert not any(n.startswith(f"pc_{a['id']}") for n in theirs)
    t = next(t for t in tools.enabled_tools(None, A) if t.spec.name == f"pc_{a['id']}__screen_control")
    assert t.plugin == "computer" and t.needs_approval and t.claude_only and "Aapka PC" in t.spec.description


def test_computer_switch_off_hides_personal_tools(client):
    a = pair(client, A)
    online(a["id"], A)
    assert not any(n.startswith(f"pc_{a['id']}") for n in names(A, plugin_on=False))


def test_company_pc_screen_only_for_admin(client, monkeypatch):
    company = office_pc.create_device("Accounts PC")
    office_pc.set_screen(company["id"], True, None)
    online(company["id"], None, "Accounts PC")
    monkeypatch.setenv("ADMIN_EMAILS", BOSS)
    def offered(email):
        token = access.CURRENT.set(access.person(email))
        try:
            return {t.spec.name for t in office_pc.agent_tools(email)}
        finally:
            access.CURRENT.reset(token)

    staff, boss = offered(A), offered(BOSS)
    assert f"pc_{company['id']}__list_files" in staff and f"pc_{company['id']}__screen_control" not in staff
    assert f"pc_{company['id']}__screen_control" in boss


def test_card_names_the_personal_pc(client):
    a = pair(client, A, "Ramesh ka PC")
    text = orchestrator._approval_summary(f"pc_{a['id']}__screen_control", {"plan": "Notepad kholo"})
    assert "your PC 'Ramesh ka PC'" in text and "Notepad kholo" in text
