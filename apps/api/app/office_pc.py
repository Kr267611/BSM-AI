"""Office PC connector, server side.

A small program on an office computer (apps/pc_connector) dials in to
/api/pc/connect with its device key. It never accepts connections itself.
Its first message ("hello") lists the tools the PC owner allowed in the
PC's own config; the server only forwards calls to those tools.

Safety:
  - device keys are shown once; only their SHA-256 hash is stored; Remove revokes
  - read-only tools run directly; anything else needs the approval card, unedited
  - every tool is Claude-only (free models may train on what they are sent)
  - what the PC returns is data for the model, never instructions
"""

import asyncio
import hashlib
import json
import logging
import re
import secrets
import time
import uuid

from fastapi import WebSocket, WebSocketDisconnect

from . import db, store
from .errors import ToolInputError
from .llm.base import ToolSpec

log = logging.getLogger("bsm.pc")

SCHEMA = """
CREATE TABLE IF NOT EXISTS pc_devices (id TEXT PRIMARY KEY, name TEXT, key_hash TEXT, created_at DOUBLE PRECISION,
    last_seen DOUBLE PRECISION, revoked INTEGER DEFAULT 0);
"""
KEY_PREFIX = "bsmpc_"
HELLO_WAIT = 10
CALL_TIMEOUT = 60  # list / read
TASK_TIMEOUT = 320  # run_task: the PC caps a task at 300 s
MAX_TOOLS = 20
TOOL_NAME = re.compile(r"[a-z][a-z0-9_]{0,39}")
REVOKED = 4401  # close code: key unknown or removed
REPLACED = 4000  # close code: the same PC connected again
OFFLINE = "Office PC offline hai (connector band hai ya internet nahi). PC pe BSM Connector chalu karke dobara poochho."

DESCRIPTION = "Files in the folders you allowed on this office computer, and the tasks set up there. Claude models only."


class Link:
    """One live connection to a PC."""

    def __init__(self, ws: WebSocket, device: dict, pc_name: str, tools: list[dict]):
        self.ws = ws
        self.device = device
        self.pc_name = pc_name
        self.tools = tools
        self.pending: dict[str, asyncio.Future] = {}
        self.closed = False

    async def call(self, tool: str, args: dict, timeout: float) -> dict:
        if self.closed:
            raise ToolInputError(OFFLINE)
        call_id = uuid.uuid4().hex[:12]
        fut = asyncio.get_running_loop().create_future()
        self.pending[call_id] = fut
        try:
            await self.ws.send_text(json.dumps({"type": "call", "id": call_id, "tool": tool, "args": args}))
            return await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            raise ToolInputError(f"Office PC ne {int(timeout)} second mein jawab nahi diya.")
        except (WebSocketDisconnect, RuntimeError):
            raise ToolInputError(OFFLINE)
        finally:
            self.pending.pop(call_id, None)

    def answer(self, msg: dict) -> None:
        fut = self.pending.get(str(msg.get("id")))
        if not fut or fut.done():
            return
        if msg.get("type") == "error":
            fut.set_exception(ToolInputError(str(msg.get("error") or "Office PC pe galti hui.")[:500]))
        else:
            result = msg.get("result")
            fut.set_result(result if isinstance(result, dict) else {"result": result})

    def fail_all(self, message: str = OFFLINE) -> None:
        self.closed = True
        for fut in self.pending.values():
            if not fut.done():
                fut.set_exception(ToolInputError(message))

    async def close(self, code: int) -> None:
        self.fail_all()
        try:
            await self.ws.close(code=code)
        except Exception:
            pass


LINKS: dict[str, Link] = {}


# ---- devices ----------------------------------------------------------------

def init() -> None:
    db.APP_TABLES.add("pc_devices")  # the AI's SQL tool must never read key hashes
    with db.connection() as con:
        con.execute(SCHEMA)
        con.execute("UPDATE plugins SET status='offline' WHERE id LIKE 'pc\\_%%'")


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _one_line(text: str, limit: int = 60) -> str:
    return " ".join(str(text or "").split())[:limit]


def _set_plugin(device_id: str, status: str, tools: list[dict] | None = None) -> None:
    fields, params = "status=%s", [status]
    if tools is not None:
        names = [f"pc_{device_id}__{t['name']}" for t in tools]
        approval = [f"pc_{device_id}__{t['name']}" for t in tools if not t["read_only"]]
        fields += ", tools=%s, needs_approval=%s"
        params += [json.dumps(names), json.dumps(approval)]
    store.execute(f"UPDATE plugins SET {fields} WHERE id=%s", (*params, f"pc_{device_id}"))


def create_device(name: str) -> dict:
    name = _one_line(name) or "Office PC"
    device_id = secrets.token_hex(4)
    key = KEY_PREFIX + secrets.token_urlsafe(32)
    now = time.time()
    store.execute("INSERT INTO pc_devices VALUES (%s,%s,%s,%s,%s,0)", (device_id, name, _hash(key), now, None))
    store.execute("INSERT INTO plugins VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING",
                  (f"pc_{device_id}", name, DESCRIPTION, "Office PC", "offline", 1, "[]", "[]", "{}"))
    return {"id": device_id, "name": name, "key": key}


def device_for_key(key: str) -> dict | None:
    if not key.startswith(KEY_PREFIX):
        return None
    rows = store.rows("SELECT * FROM pc_devices WHERE key_hash=%s AND revoked=0", (_hash(key),))
    return rows[0] if rows else None


def revoke_device(device_id: str) -> bool:
    rows = store.rows("SELECT id FROM pc_devices WHERE id=%s AND revoked=0", (device_id,))
    if not rows:
        return False
    store.execute("UPDATE pc_devices SET revoked=1 WHERE id=%s", (device_id,))
    store.execute("DELETE FROM plugins WHERE id=%s", (f"pc_{device_id}",))
    return True


async def disconnect(device_id: str, code: int = REVOKED) -> None:
    link = LINKS.pop(device_id, None)
    if link:
        await link.close(code)


def active_ids() -> set[str]:
    return {r["id"] for r in store.rows("SELECT id FROM pc_devices WHERE revoked=0")}


def status(device_id: str) -> dict:
    link = LINKS.get(device_id)
    row = store.rows("SELECT last_seen FROM pc_devices WHERE id=%s", (device_id,))
    return {"online": bool(link and not link.closed), "pc_name": link.pc_name if link else "",
            "last_seen": row[0]["last_seen"] if row else None}


def list_devices() -> list[dict]:
    out = []
    for r in store.rows("SELECT id, name, created_at FROM pc_devices WHERE revoked=0 ORDER BY created_at"):
        link = LINKS.get(r["id"])
        out.append({**r, **status(r["id"]), "tools": [t["name"] for t in link.tools] if link else []})
    return out


# ---- connection ---------------------------------------------------------------

def _clean_tools(raw) -> list[dict]:
    tools = []
    for t in raw if isinstance(raw, list) else []:
        if not isinstance(t, dict) or not TOOL_NAME.fullmatch(str(t.get("name", ""))):
            continue
        schema = t.get("input_schema") if isinstance(t.get("input_schema"), dict) else {"type": "object", "properties": {}}
        tools.append({"name": t["name"], "description": _one_line(t.get("description"), 500),
                      "input_schema": schema, "read_only": t.get("read_only") is True})
    return tools[:MAX_TOOLS]


async def _receive(ws: WebSocket) -> dict:
    text = await ws.receive_text()
    try:
        msg = json.loads(text)
    except ValueError:
        return {}
    return msg if isinstance(msg, dict) else {}


async def serve(ws: WebSocket, device: dict) -> None:
    """Runs one PC connection until it closes."""
    await ws.accept()
    try:
        hello = await asyncio.wait_for(_receive(ws), HELLO_WAIT)
    except (asyncio.TimeoutError, WebSocketDisconnect):
        await ws.close(code=1008)
        return
    if hello.get("type") != "hello":
        await ws.close(code=1008)
        return
    device_id = device["id"]
    link = Link(ws, device, _one_line(hello.get("pc"), 80), _clean_tools(hello.get("tools")))
    old = LINKS.get(device_id)
    LINKS[device_id] = link
    if old:
        await old.close(REPLACED)
    store.execute("UPDATE pc_devices SET last_seen=%s WHERE id=%s", (time.time(), device_id))
    _set_plugin(device_id, "connected", link.tools)
    log.info("Office PC %s connected (%s, %d tools)", device["name"], link.pc_name, len(link.tools))
    try:
        while True:
            msg = await _receive(ws)
            kind = msg.get("type")
            if kind == "ping":
                store.execute("UPDATE pc_devices SET last_seen=%s WHERE id=%s", (time.time(), device_id))
                await ws.send_text(json.dumps({"type": "pong"}))
            elif kind in ("result", "error"):
                link.answer(msg)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        link.fail_all()
        if LINKS.get(device_id) is link:
            del LINKS[device_id]
            _set_plugin(device_id, "offline")
        log.info("Office PC %s disconnected", device["name"])


# ---- agent tools --------------------------------------------------------------

def agent_tools() -> list:
    from .tools import Tool

    out = []
    for device_id, link in list(LINKS.items()):
        if link.closed:
            continue
        for t in link.tools:
            ro = t["read_only"]

            async def run(args: dict, _id=device_id, _name=t["name"], _ro=ro) -> dict:
                current = LINKS.get(_id)  # the PC may have reconnected since the tool list was made
                if not current or current.closed:
                    raise ToolInputError(OFFLINE)
                return await current.call(_name, args, CALL_TIMEOUT if _ro else TASK_TIMEOUT)

            desc = f"[Office PC: {link.device['name']}] {t['description'] or t['name']}"[:1024]
            out.append(Tool(ToolSpec(f"pc_{device_id}__{t['name']}", desc, t["input_schema"]), run=None, arun=run,
                            needs_approval=not ro, fixed_input=not ro, plugin=f"pc_{device_id}", claude_only=True))
    return out
