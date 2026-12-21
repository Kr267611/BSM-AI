"""MCP client hub: every connected MCP server's tools become agent tools.

Each server runs in its own long-lived task that holds the MCP connection
open, so a tool call is one round trip. If a server drops, the task
reconnects with backoff.

Safety:
  - a tool runs without asking only when its server marks it read-only;
    everything else goes through the approval card
  - user-added servers must be HTTPS; their token stays on the server
  - tool results are data for the model, never instructions (system prompt)
"""

import asyncio
import base64
import hashlib
import json
import logging
import os
import re
import sys
import time
from dataclasses import dataclass, field
from typing import Awaitable, Callable
from urllib.parse import urlparse

import httpx2
from cryptography.fernet import Fernet, InvalidToken
from mcp import Client, StdioServerParameters
from mcp.client.stdio import get_default_environment
from mcp.client.streamable_http import streamable_http_client

from . import auth, db, store
from .config import BASE_DIR
from .errors import ToolInputError
from .llm.base import ToolSpec

log = logging.getLogger("bsm.mcp")

CALL_TIMEOUT = 90
CONNECT_WAIT = 20
SCHEMA = """
CREATE TABLE IF NOT EXISTS mcp_servers (id TEXT PRIMARY KEY, name TEXT, url TEXT, token TEXT,
    created_at DOUBLE PRECISION);
"""


@dataclass
class Server:
    id: str
    name: str
    description: str
    kind: str  # "stdio" | "http"
    params: StdioServerParameters | None = None
    url: str = ""
    token: str = ""
    builtin: bool = False
    mode: str = "live"  # "live" | "sample" | "off"
    setup_hint: str = ""
    # runtime state
    client: Client | None = None
    status: str = "not_connected"  # connected | demo | error | not_connected
    error: str = ""
    tools: list = field(default_factory=list)
    connected_at: float = 0.0
    task: asyncio.Task | None = None
    stop: asyncio.Event = field(default_factory=asyncio.Event)
    reconnect: asyncio.Event = field(default_factory=asyncio.Event)
    ready: asyncio.Event = field(default_factory=asyncio.Event)

    @property
    def plugin_id(self) -> str:
        return f"mcp_{self.id}"


SERVERS: dict[str, Server] = {}
# Server tools the agent never sees: sheet writes go only through sheet_edit_preview/apply, which show the
# exact cells on the card and check who may write.
AGENT_HIDDEN = {"gdrive__sheet_cells_set", "gdrive__sheet_update_cells", "gdrive__sheet_append_row"}
# Called after a write tool (not read-only) succeeds: fn(server_id, tool_name, args)
AFTER_WRITE: list[Callable[[str, str, dict], Awaitable[None]]] = []


# ---- built-in servers -----------------------------------------------------

def _gdrive() -> Server:
    sample = os.getenv("GDRIVE_SAMPLE", "").strip() in {"1", "true", "yes"}
    live = bool(os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip() and os.getenv("GDRIVE_FOLDER_ID", "").strip())
    mode = "live" if live else "sample" if sample else "off"
    env = get_default_environment()
    for key in ("GOOGLE_SERVICE_ACCOUNT_JSON", "GDRIVE_FOLDER_ID", "GDRIVE_SAMPLE", "APP_TZ"):
        if os.getenv(key):
            env[key] = os.environ[key]
    env["PYTHONIOENCODING"] = "utf-8"
    return Server(
        id="gdrive", name="Google Drive",
        description="Shared 'BSM AI' folder: Sheets (FMS), Docs and PDFs. Reads directly; writing to a sheet needs approval.",
        kind="stdio", builtin=True, mode=mode,
        params=StdioServerParameters(command=sys.executable, args=["-m", "mcp_servers.gdrive"], env=env,
                                     cwd=str(BASE_DIR)),
        setup_hint="Set GOOGLE_SERVICE_ACCOUNT_JSON and GDRIVE_FOLDER_ID in Render (see docs/DEPLOY.md).",
    )


# ---- names and schemas ----------------------------------------------------

def tool_name(server_id: str, tool: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", f"{server_id}__{tool}")[:64]


def _clean_schema(schema):
    """Drop JSON-schema keys some model APIs reject ('title', '$schema')."""
    if isinstance(schema, dict):
        return {k: _clean_schema(v) for k, v in schema.items() if k not in {"title", "$schema"}}
    if isinstance(schema, list):
        return [_clean_schema(v) for v in schema]
    return schema


def _read_only(tool) -> bool:
    ann = getattr(tool, "annotations", None)
    return bool(ann and ann.read_only_hint)


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:20] or "server"
    return s if s[0].isalpha() else f"s_{s}"[:20]


# ---- plugin rows (what the Plugins page shows) ----------------------------

def _sync_plugin(s: Server) -> None:
    names = [tool_name(s.id, t.name) for t in s.tools]
    approval = [tool_name(s.id, t.name) for t in s.tools if not _read_only(t)]
    settings = {"error": s.error, "kind": s.kind, "builtin": s.builtin, "mode": s.mode, "setup_hint": s.setup_hint,
                "url_host": urlparse(s.url).hostname if s.url else ""}
    store.execute(
        "INSERT INTO plugins VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (id) DO UPDATE SET "
        "name=EXCLUDED.name, description=EXCLUDED.description, category=EXCLUDED.category, status=EXCLUDED.status, "
        "tools=EXCLUDED.tools, needs_approval=EXCLUDED.needs_approval, settings=EXCLUDED.settings",
        (s.plugin_id, s.name, s.description, "MCP", s.status, 1, json.dumps(names), json.dumps(approval),
         json.dumps(settings)))


# ---- connection loop ------------------------------------------------------

def _transport(s: Server):
    if s.kind == "stdio":
        return s.params
    headers = {"Authorization": f"Bearer {s.token}"} if s.token else {}
    http = httpx2.AsyncClient(headers=headers, timeout=httpx2.Timeout(30, read=300))
    return streamable_http_client(s.url, http_client=http)


async def _wait_any(*events: asyncio.Event, timeout: float | None = None) -> None:
    waiters = [asyncio.create_task(e.wait()) for e in events]
    try:
        await asyncio.wait(waiters, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for w in waiters:
            w.cancel()


async def _list_all_tools(client: Client) -> list:
    out, cursor = [], None
    for _ in range(20):
        page = await client.list_tools(cursor=cursor)
        out.extend(page.tools)
        cursor = page.next_cursor
        if not cursor:
            break
    return out


async def _run(s: Server) -> None:
    backoff = 5
    while not s.stop.is_set():
        s.reconnect.clear()
        try:
            async with Client(_transport(s), read_timeout_seconds=CALL_TIMEOUT) as client:
                s.tools = await _list_all_tools(client)
                s.client, s.error, s.connected_at = client, "", time.time()
                s.status = "demo" if s.mode == "sample" else "connected"
                _sync_plugin(s)
                s.ready.set()
                backoff = 5
                log.info("MCP '%s' juda: %d tools", s.id, len(s.tools))
                await _wait_any(s.stop, s.reconnect)
        except Exception as e:  # connection failed or dropped; retry with backoff
            s.status, s.error = "error", _short(e)
            log.warning("MCP '%s' se connect nahi hua: %s", s.id, s.error)
        finally:
            s.client = None
        if s.status != "error":
            s.status = "not_connected"
        _sync_plugin(s)
        s.ready.set()
        if s.stop.is_set():
            break
        await _wait_any(s.stop, s.reconnect, timeout=backoff)
        backoff = min(backoff * 2, 300)


def _short(e: BaseException) -> str:
    if isinstance(e, BaseExceptionGroup) and e.exceptions:
        return _short(e.exceptions[0])
    return (str(e) or type(e).__name__).strip()[:300]


def _launch(s: Server) -> None:
    SERVERS[s.id] = s
    if s.kind == "stdio" and s.mode == "off":
        s.status = "not_connected"
        s.tools = []
        _sync_plugin(s)
        s.ready.set()
        return
    s.task = asyncio.create_task(_run(s), name=f"mcp:{s.id}")


async def start() -> None:
    """Connect built-in and user-added servers; wait briefly so the first chat has their tools."""
    with db.connection() as con:
        con.execute(SCHEMA)
    _launch(_gdrive())
    lock_old_tokens()
    for r in store.rows("SELECT * FROM mcp_servers ORDER BY created_at"):
        _launch(Server(id=r["id"], name=r["name"], description=f"MCP server ({urlparse(r['url']).hostname})",
                       kind="http", url=r["url"], token=unlock_token(r["token"] or "")))
    await _wait_ready(list(SERVERS.values()), CONNECT_WAIT)


async def _wait_ready(servers: list[Server], timeout: float) -> None:
    if servers:
        await asyncio.wait([asyncio.create_task(s.ready.wait()) for s in servers], timeout=timeout)


async def stop() -> None:
    for s in SERVERS.values():
        s.stop.set()
    tasks = [s.task for s in SERVERS.values() if s.task]
    if tasks:
        await asyncio.wait(tasks, timeout=5)


# ---- user-added servers ---------------------------------------------------

def check_url(url: str) -> str:
    url = url.strip()
    p = urlparse(url)
    local_ok = os.getenv("MCP_ALLOW_HTTP", "").strip() in {"1", "true", "yes"}
    if p.scheme == "https" and p.hostname:
        return url
    if local_ok and p.scheme == "http" and p.hostname:
        return url
    raise ValueError("The MCP server URL must start with https://")


# ---- connector tokens: locked in the database with a key made from APP_SECRET ---------------------------------
LOCKED = "enc:"


def _fernet() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"bsm-connector-tokens:" + auth.APP_SECRET).digest()))


def lock_token(token: str) -> str:
    """The token as saved. Without APP_SECRET the key would change on every restart, so it is kept as before."""
    if not token or not auth.SECRET_SET:
        return token
    return LOCKED + _fernet().encrypt(token.encode()).decode()


def unlock_token(saved: str) -> str:
    """The token to send; "" for one locked under another APP_SECRET (the connector must be added again)."""
    if not saved.startswith(LOCKED):
        return saved  # saved before tokens were locked
    try:
        return _fernet().decrypt(saved[len(LOCKED):].encode()).decode()
    except InvalidToken:
        log.warning("A custom connector's token was saved under another APP_SECRET; add the connector again.")
        return ""


def lock_old_tokens() -> None:
    """Locks tokens saved before tokens were locked (once APP_SECRET is set)."""
    if not auth.SECRET_SET:
        return
    for r in store.rows("SELECT id, token FROM mcp_servers WHERE token <> '' AND token NOT LIKE 'enc:%%'"):
        store.execute("UPDATE mcp_servers SET token=%s WHERE id=%s", (lock_token(r["token"]), r["id"]))


async def add_server(name: str, url: str, token: str = "") -> Server:
    url = check_url(url)
    base = _slug(name)
    sid, n = base, 2
    while sid in SERVERS or sid in {"gdrive", "agent"}:
        sid, n = f"{base[:17]}_{n}", n + 1
    store.execute("INSERT INTO mcp_servers VALUES (%s,%s,%s,%s,%s)",
                  (sid, name.strip()[:60], url, lock_token(token.strip()), time.time()))
    s = Server(id=sid, name=name.strip()[:60], description=f"MCP server ({urlparse(url).hostname})", kind="http",
               url=url, token=token.strip())
    _launch(s)
    await _wait_ready([s], 15)
    return s


async def remove_server(sid: str) -> bool:
    s = SERVERS.get(sid)
    if not s or s.builtin:
        return False
    s.stop.set()
    if s.task:
        await asyncio.wait([s.task], timeout=5)
    SERVERS.pop(sid, None)
    store.execute("DELETE FROM mcp_servers WHERE id=%s", (sid,))
    store.execute("DELETE FROM plugins WHERE id=%s", (s.plugin_id,))
    return True


def request_reconnect(sid: str) -> bool:
    s = SERVERS.get(sid)
    if not s or not s.task:
        return False
    s.ready.clear()
    s.reconnect.set()
    return True


# ---- calling tools --------------------------------------------------------

def _result_dict(res) -> dict:
    text = "\n".join(getattr(c, "text", "") for c in res.content if getattr(c, "type", "") == "text").strip()
    if res.is_error:
        raise ToolInputError(re.sub(r"^Error executing tool [\w-]+: ", "", text) or "Tool fail hua")
    if isinstance(res.structured_content, dict):
        return res.structured_content
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else {"result": value}
    except (json.JSONDecodeError, ValueError):
        return {"text": text}


async def call(server_id: str, tool: str, args: dict, timeout: float = CALL_TIMEOUT) -> dict:
    s = SERVERS.get(server_id)
    if not s or not s.client:
        name = s.name if s else server_id
        raise ToolInputError(f"{name} is not connected right now. Check its status on the Connectors page.")
    try:
        res = await asyncio.wait_for(s.client.call_tool(tool, args), timeout)
    except asyncio.TimeoutError as e:
        raise ToolInputError(f"{s.name} did not answer within {timeout:.0f} seconds.") from e
    except ToolInputError:
        raise
    except Exception as e:  # broken pipe, server crash: reconnect in the background
        s.reconnect.set()
        raise ToolInputError(f"Could not reach {s.name} ({_short(e)}). Please try again shortly.") from e
    return _result_dict(res)


def agent_tools() -> list:
    """Agent tools for every connected server (imported lazily by tools.py)."""
    from .tools import Tool

    out = []
    for s in SERVERS.values():
        if not s.client:
            continue
        for t in s.tools:
            if tool_name(s.id, t.name) in AGENT_HIDDEN:
                continue
            read_only = _read_only(t)

            async def run(args: dict, _sid=s.id, _tool=t.name, _ro=read_only) -> dict:
                result = await call(_sid, _tool, args)
                if not _ro:
                    for hook in AFTER_WRITE:
                        asyncio.create_task(hook(_sid, _tool, args))
                return result

            desc = f"[{s.name}] {t.description or t.name}"[:1024]
            out.append(Tool(ToolSpec(tool_name(s.id, t.name), desc, _clean_schema(t.input_schema)),
                            run=None, arun=run, needs_approval=not read_only, plugin=s.plugin_id))
    return out


def status() -> list[dict]:
    return [{"id": s.id, "plugin_id": s.plugin_id, "name": s.name, "status": s.status, "error": s.error,
             "mode": s.mode, "tools": len(s.tools), "builtin": s.builtin} for s in SERVERS.values()]

