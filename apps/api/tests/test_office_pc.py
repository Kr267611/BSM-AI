"""Office PC connector, server side. A fake PC talks over the test WebSocket."""

import hashlib

import pytest
from starlette.websockets import WebSocketDisconnect

from app import auth, office_pc, store
from app.errors import ToolInputError

pytestmark = pytest.mark.db

HELLO_TOOLS = [
    {"name": "list_files", "description": "Folder ki files", "read_only": True,
     "input_schema": {"type": "object", "properties": {"folder": {"type": "string"}}, "required": ["folder"]}},
    {"name": "read_file", "description": "File padho", "read_only": True,
     "input_schema": {"type": "object", "properties": {"folder": {"type": "string"}, "path": {"type": "string"}}}},
    {"name": "run_task", "description": "Task chalao", "read_only": False,
     "input_schema": {"type": "object", "properties": {"task": {"type": "string"}}}},
]


@pytest.fixture(autouse=True)
def forget_test_devices():
    """Devices made by a test are removed after it, so the local database stays clean."""
    before = {r["id"] for r in store.rows("SELECT id FROM pc_devices")}
    yield
    for r in store.rows("SELECT id FROM pc_devices"):
        if r["id"] not in before:
            store.execute("DELETE FROM plugins WHERE id=%s", (f"pc_{r['id']}",))
            store.execute("DELETE FROM pc_devices WHERE id=%s", (r["id"],))


def hello(pc="ACCOUNTS-PC"):
    return {"type": "hello", "version": "1", "pc": pc, "tools": HELLO_TOOLS}


def admin(client):
    return {"authorization": "Bearer " + client.post("/api/login", json={"password": "test-password"}).json()["token"]}


def new_device(client, name="Accounts PC"):
    r = client.post("/api/pc/devices", json={"name": name}, headers=admin(client))
    assert r.status_code == 200
    return r.json()


def connect(client, key):
    return client.websocket_connect("/api/pc/connect", headers={"authorization": f"Bearer {key}"})


def tools_of(device_id):
    return {t.spec.name: t for t in office_pc.agent_tools() if t.plugin == f"pc_{device_id}"}


def wait_tools(device_id, n=3):
    import time
    for _ in range(50):
        if len(tools_of(device_id)) == n:
            return tools_of(device_id)
        time.sleep(0.05)
    return tools_of(device_id)


def test_pairing_returns_key_once_and_hash_stored(client):
    d = new_device(client)
    assert d["key"].startswith("bsmpc_") and len(d["id"]) == 8
    row = store.rows("SELECT * FROM pc_devices WHERE id=%s", (d["id"],))[0]
    assert row["key_hash"] == hashlib.sha256(d["key"].encode()).hexdigest()
    assert d["key"] not in str(row)
    listed = client.get("/api/pc/devices", headers=admin(client)).json()
    assert any(x["id"] == d["id"] for x in listed) and all("key" not in x for x in listed)


def test_bad_or_revoked_key_refused(client):
    with pytest.raises(WebSocketDisconnect) as e:
        with connect(client, "bsmpc_wrong") as ws:
            ws.receive_json()
    assert e.value.code == 4401
    d = new_device(client, "Old PC")
    assert client.delete(f"/api/pc/devices/{d['id']}", headers=admin(client)).status_code == 200
    with pytest.raises(WebSocketDisconnect) as e:
        with connect(client, d["key"]) as ws:
            ws.receive_json()
    assert e.value.code == 4401


def test_hello_makes_agent_tools(client):
    d = new_device(client)
    with connect(client, d["key"]) as ws:
        ws.send_json(hello())
        tools = wait_tools(d["id"])
        p = f"pc_{d['id']}__"
        assert set(tools) == {p + "list_files", p + "read_file", p + "run_task"}
        assert not tools[p + "list_files"].needs_approval
        assert tools[p + "run_task"].needs_approval and tools[p + "run_task"].fixed_input
        assert all(t.claude_only for t in tools.values())
        assert "Accounts PC" in tools[p + "read_file"].spec.description
    assert wait_tools(d["id"], 0) == {}


def test_a_later_hello_updates_tools_and_screen(client):
    """A phone says hello again when Accessibility is turned on or off; the same link takes the new tools."""
    d = new_device(client)
    with connect(client, d["key"]) as ws:
        ws.send_json(hello())
        wait_tools(d["id"])
        ws.send_json({**hello(), "tools": HELLO_TOOLS[:2], "screen": {"width": 576, "height": 1280}})
        assert set(wait_tools(d["id"], 2)) == {f"pc_{d['id']}__list_files", f"pc_{d['id']}__read_file"}
        assert office_pc.LINKS[d["id"]].screen == {"width": 576, "height": 1280, "off": []}
        ws.send_json(hello())
        assert len(wait_tools(d["id"], 3)) == 3
        assert office_pc.LINKS[d["id"]].screen is None


def test_call_round_trip(client):
    d = new_device(client)
    with connect(client, d["key"]) as ws:
        ws.send_json(hello())
        tool = wait_tools(d["id"])[f"pc_{d['id']}__list_files"]
        fut = client.portal.start_task_soon(tool.arun, {"folder": "Accounts"})
        msg = ws.receive_json()
        assert msg["type"] == "call" and msg["tool"] == "list_files" and msg["args"] == {"folder": "Accounts"}
        ws.send_json({"type": "result", "id": msg["id"], "result": {"entries": [{"name": "a.xlsx"}]}})
        assert fut.result(timeout=5) == {"entries": [{"name": "a.xlsx"}]}


def test_pc_error_becomes_tool_error(client):
    d = new_device(client)
    with connect(client, d["key"]) as ws:
        ws.send_json(hello())
        tool = wait_tools(d["id"])[f"pc_{d['id']}__read_file"]
        fut = client.portal.start_task_soon(tool.arun, {"folder": "X", "path": "../a"})
        msg = ws.receive_json()
        ws.send_json({"type": "error", "id": msg["id"], "error": "Folder ke bahar ka path allowed nahi"})
        with pytest.raises(ToolInputError, match="bahar"):
            fut.result(timeout=5)


def test_call_fails_when_pc_disconnects(client):
    d = new_device(client)
    with connect(client, d["key"]) as ws:
        ws.send_json(hello())
        tool = wait_tools(d["id"])[f"pc_{d['id']}__list_files"]
        fut = client.portal.start_task_soon(tool.arun, {"folder": "Accounts"})
        ws.receive_json()
    with pytest.raises(ToolInputError, match="offline"):
        fut.result(timeout=5)


def test_ping_gets_pong(client):
    d = new_device(client)
    with connect(client, d["key"]) as ws:
        ws.send_json(hello())
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}


def test_second_connection_replaces_first(client):
    d = new_device(client)
    with connect(client, d["key"]) as ws1:
        ws1.send_json(hello())
        wait_tools(d["id"])
        with connect(client, d["key"]) as ws2:
            ws2.send_json(hello("NEW-PC"))
            with pytest.raises(WebSocketDisconnect):
                ws1.receive_json()
            assert len(wait_tools(d["id"])) == 3
            assert office_pc.LINKS[d["id"]].pc_name == "NEW-PC"


def test_remove_drops_live_connection(client):
    d = new_device(client)
    with connect(client, d["key"]) as ws:
        ws.send_json(hello())
        wait_tools(d["id"])
        client.delete(f"/api/pc/devices/{d['id']}", headers=admin(client))
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
        assert e.value.code == 4401
    assert tools_of(d["id"]) == {}


def someone():
    return {"authorization": "Bearer " + auth.make_token("ramesh@bhaskarsilkmills.in")[0]}


def test_devices_endpoints_admin_only(client, monkeypatch):
    H = someone()
    monkeypatch.setenv("ADMIN_EMAILS", "boss@bhaskarsilkmills.in")
    assert client.post("/api/pc/devices", json={"name": "X"}, headers=H).status_code == 403
    assert client.get("/api/pc/devices", headers=H).json() == []  # not admin: only own PCs (none)
    assert client.delete("/api/pc/devices/abcd1234", headers=H).status_code == 404


def test_plugins_lists_pc_row_with_online(client):
    d = new_device(client, "Dispatch PC")
    H = admin(client)
    row = next(p for p in client.get("/api/plugins", headers=H).json() if p["id"] == f"pc_{d['id']}")
    assert row["pc"]["online"] is False and row["name"] == "Dispatch PC"
    with connect(client, d["key"]) as ws:
        ws.send_json(hello())
        wait_tools(d["id"])
        row = next(p for p in client.get("/api/plugins", headers=H).json() if p["id"] == f"pc_{d['id']}")
        assert row["pc"]["online"] is True and row["pc"]["pc_name"] == "ACCOUNTS-PC"
    client.delete(f"/api/pc/devices/{d['id']}", headers=H)
    assert all(p["id"] != f"pc_{d['id']}" for p in client.get("/api/plugins", headers=H).json())


def test_screen_switch_off_by_default_admin_only(client, monkeypatch):
    d = new_device(client, "Screen PC")
    H = admin(client)
    assert office_pc.screen_switch(d["id"]) is False
    with connect(client, d["key"]) as ws:
        ws.send_json({**hello(), "screen": {"width": 1920, "height": 1080, "off": ["hold_key"]}})
        wait_tools(d["id"])
        row = next(p for p in client.get("/api/plugins", headers=H).json() if p["id"] == f"pc_{d['id']}")
        assert row["pc"]["screen_ready"] is True and row["pc"]["screen_enabled"] is False
        assert f"pc_{d['id']}__screen_control" not in tools_of(d["id"])
        r = client.put(f"/api/pc/devices/{d['id']}/screen", json={"enabled": True}, headers=H)
        assert r.status_code == 200 and office_pc.screen_switch(d["id"]) is True
        assert f"pc_{d['id']}__screen_control" in tools_of(d["id"])
    monkeypatch.setenv("ADMIN_EMAILS", "boss@bhaskarsilkmills.in")
    assert client.put(f"/api/pc/devices/{d['id']}/screen", json={"enabled": False}, headers=someone()).status_code == 404


def test_hello_without_screen_has_no_screen(client):
    d = new_device(client, "Plain PC")
    with connect(client, d["key"]) as ws:
        ws.send_json(hello())
        wait_tools(d["id"])
        assert office_pc.LINKS[d["id"]].screen is None
        assert office_pc.status(d["id"])["screen_ready"] is False
