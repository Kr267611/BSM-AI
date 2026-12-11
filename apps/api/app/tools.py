"""Tools the agent can call. Each tool is plain Python; later each group
becomes its own MCP server (warehouse, docs, whatsapp, sheets) without
changing the agent loop.

Safety is enforced here, not in the prompt:
  - SQL is read-only (read-only connection + query_only + SELECT/WITH only + row limit)
  - write tools (wa_send, sheet_append_row) are marked needs_approval; the
    orchestrator pauses for a human before running them
"""

import json
import re
import sqlite3
import time
import uuid
from dataclasses import dataclass
from typing import Callable

from . import store
from .config import DOCS_DIR, ROWS_TO_MODEL, SQL_ROW_LIMIT, WAREHOUSE_DB
from .llm.base import ToolSpec


@dataclass
class Tool:
    spec: ToolSpec
    run: Callable[[dict], dict]
    needs_approval: bool = False
    plugin: str = "warehouse"


class ToolInputError(Exception):
    pass


def _ro_connection() -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{WAREHOUSE_DB.as_posix()}?mode=ro", uri=True, timeout=5)
    con.execute("PRAGMA query_only = ON")
    return con


def sql_list_tables(_: dict) -> dict:
    con = _ro_connection()
    try:
        names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        out = []
        for n in names:
            count = con.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0]
            out.append({"table": n, "rows": count})
        return {"tables": out}
    finally:
        con.close()


def sql_describe(args: dict) -> dict:
    table = str(args.get("table", ""))
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table):
        raise ToolInputError("table ka naam sirf letters, numbers aur _ ho sakta hai")
    con = _ro_connection()
    try:
        cols = con.execute(f'PRAGMA table_info("{table}")').fetchall()
        if not cols:
            raise ToolInputError(f"table '{table}' nahi mili. sql_list_tables se naam dekho.")
        sample = con.execute(f'SELECT * FROM "{table}" LIMIT 3').fetchall()
        return {"table": table, "columns": [{"name": c[1], "type": c[2]} for c in cols],
                "sample_rows": [list(r) for r in sample]}
    finally:
        con.close()


def sql_query(args: dict) -> dict:
    sql = str(args.get("sql", "")).strip().rstrip(";").strip()
    if not re.match(r"(?is)^(select|with)\b", sql):
        raise ToolInputError("Sirf SELECT ya WITH query chal sakti hai (read-only).")
    if ";" in sql:
        raise ToolInputError("Ek baar mein ek hi query bhejo.")
    con = _ro_connection()
    try:
        started = time.perf_counter()
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description or []]
        data = cur.fetchmany(SQL_ROW_LIMIT + 1)
        truncated = len(data) > SQL_ROW_LIMIT
        data = [list(r) for r in data[:SQL_ROW_LIMIT]]
        return {"columns": cols, "rows": data, "row_count": len(data), "truncated": truncated,
                "ms": round((time.perf_counter() - started) * 1000, 1), "sql": sql}
    except sqlite3.Error as e:
        raise ToolInputError(f"SQL error: {e}") from e
    finally:
        con.close()


def _doc_chunks() -> list[dict]:
    chunks = []
    for path in sorted(DOCS_DIR.glob("*.md")):
        title, section = path.stem, ""
        for block in path.read_text(encoding="utf-8").split("\n\n"):
            block = block.strip()
            if block.startswith("# "):
                title = block[2:].strip()
            elif block.startswith("## "):
                section = block[3:].strip()
            elif block:
                chunks.append({"source": title, "file": path.name, "section": section, "text": block})
    return chunks


def docs_search(args: dict) -> dict:
    """Keyword search over sample docs. Production: pgvector + full-text hybrid search + rerank."""
    query = str(args.get("query", ""))
    terms = {t for t in re.findall(r"[a-z0-9₹]+", query.lower()) if len(t) > 2}
    scored = []
    for c in _doc_chunks():
        hay = (c["text"] + " " + c["section"] + " " + c["source"]).lower()
        score = sum(hay.count(t) for t in terms)
        if score:
            scored.append((score, c))
    scored.sort(key=lambda x: -x[0])
    return {"query": query, "results": [c for _, c in scored[:5]]}


def wa_send(args: dict) -> dict:
    recipients = args.get("to") or []
    if isinstance(recipients, str):
        recipients = [recipients]
    body = str(args.get("message", ""))
    if not recipients or not body:
        raise ToolInputError("'to' (list) aur 'message' dono chahiye")
    for r in recipients:
        store.execute("INSERT INTO outbox VALUES (?,?,?,?,?,?)",
                      (uuid.uuid4().hex[:12], "whatsapp", str(r), body.replace("{name}", str(r)), "queued_demo", time.time()))
    return {"status": "queued", "queued": len(recipients), "mode": "demo",
            "note": "Demo mode: message outbox mein save hua, WhatsApp pe nahi gaya."}


def sheet_append_row(args: dict) -> dict:
    sheet = str(args.get("sheet", ""))
    values = args.get("values") or []
    if not sheet or not values:
        raise ToolInputError("'sheet' aur 'values' dono chahiye")
    store.execute("INSERT INTO outbox VALUES (?,?,?,?,?,?)",
                  (uuid.uuid4().hex[:12], "sheet", sheet, json.dumps(values), "queued_demo", time.time()))
    return {"status": "queued", "mode": "demo", "sheet": sheet, "values": values}


TOOLS: dict[str, Tool] = {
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
        "Read-only SQLite SELECT query chalao. Totals ke liye SUM/COUNT/GROUP BY use karo, poori rows mat mangao. "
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
    "sheet_append_row": Tool(ToolSpec(
        "sheet_append_row",
        "Google Sheet mein ek row jodo. Chalne se pehle user approval maanga jaata hai.",
        {"type": "object", "properties": {
            "sheet": {"type": "string", "description": "Sheet/tab ka naam"},
            "values": {"type": "array", "items": {"type": "string"}}},
         "required": ["sheet", "values"], "additionalProperties": False}),
        sheet_append_row, needs_approval=True, plugin="google_sheets"),
}


def enabled_tools() -> list[Tool]:
    enabled = {r["id"] for r in store.rows("SELECT id FROM plugins WHERE enabled=1")}
    return [t for t in TOOLS.values() if t.plugin in enabled]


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
    if "results" in result:
        return len(result["results"])
    return 0
