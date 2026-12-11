"""Tools the agent can call: built-in Python tools plus every tool of the
connected MCP servers (mcp_hub), filtered by enabled plugins and by bot.

Safety is enforced here, not in the prompt:
  - SQL is read-only (READ ONLY transaction as a role that can only read the
    warehouse schema + statement timeout + SELECT/WITH only + row limit)
  - write tools (wa_send, MCP tools not marked read-only) are marked
    needs_approval; the orchestrator pauses for a human before running them
"""

import asyncio
import json
import re
import time
import uuid
from dataclasses import dataclass
from typing import Awaitable, Callable

import psycopg
from psycopg import sql as psql

from . import db, mcp_hub, rag, store
from .config import ROWS_TO_MODEL, SQL_ROW_LIMIT
from .errors import ToolInputError
from .llm.base import ToolSpec


@dataclass
class Tool:
    spec: ToolSpec
    run: Callable[[dict], dict] | None  # sync tools run in a thread
    needs_approval: bool = False
    plugin: str | None = "warehouse"  # None = always on (no plugin switch)
    arun: Callable[[dict], Awaitable[dict]] | None = None  # async tools (MCP)

    async def call(self, args: dict) -> dict:
        if self.arun:
            return await self.arun(args)
        return await asyncio.to_thread(self.run, args)


def sql_list_tables(_: dict) -> dict:
    tables = db.rows("SELECT table_name FROM information_schema.tables WHERE table_schema = %s "
                     "AND table_type = 'BASE TABLE' ORDER BY table_name", (db.WAREHOUSE,))
    out = []
    for t in tables:
        name = t["table_name"]
        count = db.rows(psql.SQL("SELECT COUNT(*) AS n FROM {}.{}").format(
            psql.Identifier(db.WAREHOUSE), psql.Identifier(name)))[0]["n"]
        out.append({"table": name, "rows": count})
    return {"tables": out}


def sql_describe(args: dict) -> dict:
    table = str(args.get("table", ""))
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table):
        raise ToolInputError("table ka naam sirf letters, numbers aur _ ho sakta hai")
    cols = db.rows("SELECT column_name, data_type FROM information_schema.columns "
                   "WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position", (db.WAREHOUSE, table))
    if not cols:
        raise ToolInputError(f"table '{table}' nahi mili. sql_list_tables se naam dekho.")
    _, sample, _ = db.run_readonly(f'SELECT * FROM "{table}" LIMIT 3', 3)
    return {"table": table, "columns": [{"name": c["column_name"], "type": c["data_type"]} for c in cols],
            "sample_rows": sample}


def sql_query(args: dict) -> dict:
    sql = str(args.get("sql", "")).strip().rstrip(";").strip()
    if not re.match(r"(?is)^(select|with)\b", sql):
        raise ToolInputError("Sirf SELECT ya WITH query chal sakti hai (read-only).")
    if ";" in sql:
        raise ToolInputError("Ek baar mein ek hi query bhejo.")
    started = time.perf_counter()
    try:
        cols, data, truncated = db.run_readonly(sql, SQL_ROW_LIMIT)
    except PermissionError as e:
        raise ToolInputError(str(e)) from e
    except psycopg.Error as e:
        msg = (e.diag.message_primary if getattr(e, "diag", None) and e.diag.message_primary else str(e)).strip()
        hint = getattr(getattr(e, "diag", None), "message_hint", None)
        raise ToolInputError(f"SQL error: {msg}" + (f" (hint: {hint})" if hint else "")) from e
    return {"columns": cols, "rows": data, "row_count": len(data), "truncated": truncated,
            "ms": round((time.perf_counter() - started) * 1000, 1), "sql": sql}


def docs_search(args: dict) -> dict:
    """Hybrid search over company documents: full-text + pgvector (when an embedding key is set)."""
    query = str(args.get("query", "")).strip()
    if not query:
        raise ToolInputError("'query' khaali hai")
    return rag.search(query)


def wa_send(args: dict) -> dict:
    recipients = args.get("to") or []
    if isinstance(recipients, str):
        recipients = [recipients]
    body = str(args.get("message", ""))
    if not recipients or not body:
        raise ToolInputError("'to' (list) aur 'message' dono chahiye")
    for r in recipients:
        store.execute("INSERT INTO outbox VALUES (%s,%s,%s,%s,%s,%s)",
                      (uuid.uuid4().hex[:12], "whatsapp", str(r), body.replace("{name}", str(r)), "queued_demo", time.time()))
    return {"status": "queued", "queued": len(recipients), "mode": "demo",
            "note": "Demo mode: message outbox mein save hua, WhatsApp pe nahi gaya."}


def skill_read(args: dict) -> dict:
    sid = str(args.get("skill", "")).strip()
    sk = store.get_skill(sid)
    if not sk:
        names = ", ".join(s["id"] for s in store.skills()) or "koi nahi"
        raise ToolInputError(f"Skill '{sid}' nahi mili. Maujood skills: {names}")
    return {"skill": sk["id"], "name": sk["name"], "text": sk["content"]}


TOOLS: dict[str, Tool] = {
    "skill_read": Tool(ToolSpec(
        "skill_read",
        "Company ka likha hua kaam ka tareeka (skill) poora padho. System prompt mein 'Skills' list hai; "
        "jab sawaal kisi skill ke kaam ka ho, jawab dene se pehle ye chalao.",
        {"type": "object", "properties": {"skill": {"type": "string", "description": "Skill ki id, jaise fms"}},
         "required": ["skill"], "additionalProperties": False}), skill_read, plugin=None),
    "sql_list_tables": Tool(ToolSpec(
        "sql_list_tables",
        "Warehouse (ERP + FMS ka synced data) ki saari tables aur unki row count. Naye sawaal pe pehle yahi dekho.",
        {"type": "object", "properties": {}, "additionalProperties": False}), sql_list_tables),
    "sql_describe": Tool(ToolSpec(
        "sql_describe",
        "Ek table ki columns, types aur 3 sample rows. Query likhne se pehle columns confirm karo.",
        {"type": "object", "properties": {"table": {"type": "string", "description": "Table ka naam"}},
         "required": ["table"], "additionalProperties": False}), sql_describe),
    "sql_query": Tool(ToolSpec(
        "sql_query",
        "Read-only PostgreSQL SELECT query chalao (warehouse schema). Totals ke liye SUM/COUNT/GROUP BY use karo, poori rows mat mangao. "
        f"Max {SQL_ROW_LIMIT} rows wapas aati hain. Error aaye to query theek karke dobara chalao.",
        {"type": "object", "properties": {"sql": {"type": "string", "description": "SELECT ya WITH query"}},
         "required": ["sql"], "additionalProperties": False}), sql_query),
    "docs_search": Tool(ToolSpec(
        "docs_search",
        "Company documents (SOP, policy, payment terms, contracts) mein dhoondho. Text wale sawaalon ke liye; numbers ke liye SQL.",
        {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"], "additionalProperties": False}),
        docs_search, plugin="docs"),
    "wa_send": Tool(ToolSpec(
        "wa_send",
        "WhatsApp message bhejo (Meta-approved template se). Chalne se pehle user approval maanga jaata hai. "
        "message mein {name} likho to har recipient ka naam bhar jaayega.",
        {"type": "object", "properties": {
            "to": {"type": "array", "items": {"type": "string"}, "description": "Recipients (doer/party ke naam)"},
            "template": {"type": "string", "description": "Template ka naam, jaise task_reminder"},
            "message": {"type": "string"}},
         "required": ["to", "message"], "additionalProperties": False}), wa_send, needs_approval=True, plugin="whatsapp"),
}


def enabled_tools(plugins: list[str] | None = None) -> list[Tool]:
    """Tools of enabled plugins; `plugins` (a bot's list) narrows it further."""
    enabled = {r["id"] for r in store.rows("SELECT id FROM plugins WHERE enabled=1")}
    if plugins is not None:
        enabled &= set(plugins)
    return [t for t in [*TOOLS.values(), *mcp_hub.agent_tools()] if t.plugin is None or t.plugin in enabled]


def for_model(result: dict) -> str:
    """What the model sees: a capped JSON version (cost control). The UI gets the full result."""
    if "rows" in result and len(result["rows"]) > ROWS_TO_MODEL:
        capped = {**result, "rows": result["rows"][:ROWS_TO_MODEL],
                  "note": f"Sirf pehli {ROWS_TO_MODEL} rows dikhayi hain ({result['row_count']} mein se). Aggregate query use karo."}
        return json.dumps(capped, default=str, ensure_ascii=False)
    return json.dumps(result, default=str, ensure_ascii=False)


def rows_read(result: dict) -> int:
    if "row_count" in result:
        return int(result["row_count"])
    if "sample_rows" in result:
        return len(result["sample_rows"])
    if "results" in result and isinstance(result["results"], list):
        return len(result["results"])
    if "files" in result and isinstance(result["files"], list):
        return len(result["files"])
    return 0
