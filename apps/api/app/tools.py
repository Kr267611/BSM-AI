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

from . import access, attached_sheets, chrome_link, db, departments, drive_edit, drive_sync, fms_ask, fms_chat, fms_fix, fms_shelf, google_login, gsheets, mcp_hub, mydrive, office_pc, personal_memory, rag, sheet_edit, store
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
    card: Callable[[dict], dict | None] | None = None  # what the approval card shows (from saved state)
    fixed_input: bool = False  # the approval card cannot change this tool's input
    precheck: Callable[[dict], str | None] | None = None  # a refusal message means: no card, don't run
    on_reject: Callable[[dict], None] | None = None
    claude_only: bool = False  # company data that must not reach free models (they may train on it)
    # Permission mode Auto: True = this call may run without the card. None = always the card (messages, new websites,
    # anything that can send data out of the company).
    auto: Callable[[dict], bool] | None = None

    async def call(self, args: dict) -> dict:
        if self.arun:
            return await self.arun(args)
        return await asyncio.to_thread(self.run, args)


def _sql_level() -> str:
    level = access.sql_level(access.CURRENT.get())
    if not level:
        raise ToolInputError(access.NO_ACCESS)
    return level


def sql_list_tables(_: dict) -> dict:
    level = _sql_level()
    tables = db.rows("SELECT table_name FROM information_schema.tables WHERE table_schema = %s "
                     "AND table_type = 'BASE TABLE' ORDER BY table_name", (db.WAREHOUSE,))
    out = []
    for t in tables:
        name = t["table_name"]
        if name in db.CLOSED and level != "full":
            continue
        count = db.rows(psql.SQL("SELECT COUNT(*) AS n FROM {}.{}").format(
            psql.Identifier(db.WAREHOUSE), psql.Identifier(name)))[0]["n"]
        out.append({"table": name, "rows": count})
    return {"tables": out}


def sql_describe(args: dict) -> dict:
    table = str(args.get("table", ""))
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", table):
        raise ToolInputError("a table name may contain only letters, numbers and _")
    level = _sql_level()
    if table in db.CLOSED and level != "full":
        raise ToolInputError(db.NO_TABLE_ACCESS)
    cols = db.rows("SELECT column_name, data_type FROM information_schema.columns "
                   "WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position", (db.WAREHOUSE, table))
    if not cols:
        raise ToolInputError(f"table '{table}' not found. Check the names with sql_list_tables.")
    _, sample, _ = db.run_readonly(f'SELECT * FROM "{table}" LIMIT 3', 3, level)
    sheet = {c["name"]: {"heading": c["header"], "letter": c["letter"]}
             for c in drive_sync.statuses().get(table, {}).get("columns", [])}
    return {"table": table, "columns": [{"name": c["column_name"], "type": c["data_type"], **sheet.get(c["column_name"], {})}
                                        for c in cols], "sample_rows": sample, **_sheets_read(table)}


def _sheets_read(sql: str) -> dict:
    note = drive_sync.read_note(sql)
    return {"sheets": note} if note else {}


def sql_query(args: dict) -> dict:
    sql = str(args.get("sql", "")).strip().rstrip(";").strip()
    if not re.match(r"(?is)^(select|with)\b", sql):
        raise ToolInputError("Only SELECT or WITH queries can run (read-only).")
    if ";" in sql:
        raise ToolInputError("Send one query at a time.")
    level = _sql_level()
    started = time.perf_counter()
    try:
        cols, data, truncated = db.run_readonly(sql, SQL_ROW_LIMIT, level)
    except PermissionError as e:
        raise ToolInputError(str(e)) from e
    except psycopg.Error as e:
        msg = (e.diag.message_primary if getattr(e, "diag", None) and e.diag.message_primary else str(e)).strip()
        hint = getattr(getattr(e, "diag", None), "message_hint", None)
        raise ToolInputError(f"SQL error: {msg}" + (f" (hint: {hint})" if hint else "")) from e
    return {"columns": cols, "rows": data, "row_count": len(data), "truncated": truncated,
            "ms": round((time.perf_counter() - started) * 1000, 1), "sql": sql, **_sheets_read(sql)}


def docs_search(args: dict) -> dict:
    """Hybrid search over company documents: full-text + pgvector (when an embedding key is set)."""
    query = str(args.get("query", "")).strip()
    if not query:
        raise ToolInputError("'query' is empty")
    return rag.search(query)


def wa_send(args: dict) -> dict:
    recipients = args.get("to") or []
    if isinstance(recipients, str):
        recipients = [recipients]
    body = str(args.get("message", ""))
    if not recipients or not body:
        raise ToolInputError("both 'to' (a list) and 'message' are needed")
    for r in recipients:
        store.execute("INSERT INTO outbox VALUES (%s,%s,%s,%s,%s,%s)",
                      (uuid.uuid4().hex[:12], "whatsapp", str(r), body.replace("{name}", str(r)), "queued_demo", time.time()))
    return {"status": "queued", "queued": len(recipients), "mode": "demo",
            "note": "Demo mode: the message was saved to the outbox and not sent on WhatsApp."}


def skill_read(args: dict) -> dict:
    sid = str(args.get("skill", "")).strip()
    sk = store.get_skill(sid)
    who = access.CURRENT.get()
    if not sk or not departments.skill_open_to(who, sid):
        names = ", ".join(s["id"] for s in store.skills() if departments.skill_open_to(who, s["id"])) or "none"
        raise ToolInputError(f"Skill '{sid}' not found. Available skills: {names}")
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


MYDRIVE_TOOLS: dict[str, Tool] = {
    "mydrive_search": Tool(ToolSpec(
        "mydrive_search",
        "User ki APNI Google Drive mein file dhoondho (naam ya andar ke text se). Spelling ki chhoti galti aur adhura "
        "naam chal jaata hai; result 'match' % ke hisaab se lage hote hain. Sirf wahi files dikhti hain jinka access "
        "is user ke paas hai. Jab user kisi sheet/doc ka naam le, pehle yahi chalao. Kuch na mile to naam ka ek khaas "
        "shabd leke dobara chalao; 'nahi mila' tabhi bolo jab 2 koshish ho chuki hon.",
        {"type": "object", "properties": {
            "query": {"type": "string", "description": "File ka naam ya uska hissa, jaise 'Nigeria Sales' ya 'FMS old grey'"},
            "type": {"type": "string", "enum": ["any", "sheet", "doc", "pdf"], "description": "File ka type (default any)"}},
         "required": ["query"], "additionalProperties": False}), mydrive.mydrive_search, plugin=None),
    "mydrive_read": Tool(ToolSpec(
        "mydrive_read",
        f"User ki Drive ki ek file padho. Sheet: columns aur max {mydrive.MAX_ROWS} rows (tab chuno; filter se sirf "
        "milti-julti rows). Doc/PDF: text. Total, sum, ginti ke liye ye NAHI, mydrive_sheet_total chalao.",
        {"type": "object", "properties": {
            "file_id": {"type": "string", "description": "mydrive_search se mili id (ya file ka link)"},
            "tab": {"type": "string", "description": "Sheet ka tab (khaali = pehla tab)"},
            "filter": {"type": "string", "description": "Sirf wo rows jinme ye text ho"},
            "header_row": {"type": "integer", "description": "Headings kis row mein hain (khaali = khud dhoondho)"},
            "max_rows": {"type": "integer"}},
         "required": ["file_id"], "additionalProperties": False}), mydrive.mydrive_read, plugin=None),
    "mydrive_sheet_total": Tool(ToolSpec(
        "mydrive_sheet_total",
        "User ki Drive ki sheet ka pakka hisaab: columns ka SUM aur rows ki ginti, chaho to group_by (jaise party-wise) "
        "aur filter ke saath. Sheet ke har total/sum ke liye yahi chalao; khud jod-ghata mat karo. Column ke naam "
        "mydrive_read ke columns se exactly do.",
        {"type": "object", "properties": {
            "file_id": {"type": "string"},
            "tab": {"type": "string"},
            "sum_columns": {"type": "array", "items": {"type": "string"}, "description": "Jinka total chahiye"},
            "group_by": {"type": "string", "description": "Is column ke hisaab se alag-alag total"},
            "filter_column": {"type": "string"},
            "filter_value": {"type": "string", "description": "filter_column mein ye text ho to hi gino"},
            "header_row": {"type": "integer"}},
         "required": ["file_id"], "additionalProperties": False}), mydrive.mydrive_sheet_total, plugin=None),
    "mydrive_create_sheet": Tool(ToolSpec(
        "mydrive_create_sheet",
        "User ki apni Google Drive mein NAYI Google Sheet banao (report, list, hisaab). Company data ke tab mein 'sql' "
        f"do (read-only SELECT): server khud poori query chala ke rows bharta hai (max {gsheets.ROW_LIMIT:,} rows), tum "
        "rows copy mat karo. Doosre data (Drive file, PC) ke liye 'columns' + 'rows' do. Header bold/freeze, filter, "
        "column width aur ₹/date format apne aap lagte hain; 'formats' se badal sakte ho. 'formulas' se total ya "
        "calculation (jaise {cell: 'D2', formula: '=B2*C2', fill_down: true}). Purani sheet badalni ho to ye NAHI. "
        "User ke maangne pe hi banao.",
        {"type": "object", "properties": {
            "title": {"type": "string", "description": "Sheet ka naam, jaise 'Outstanding Dec 2026'"},
            "tabs": {"type": "array", "maxItems": gsheets.MAX_TABS, "items": {"type": "object", "properties": {
                "name": {"type": "string", "description": "Tab ka naam"},
                "sql": {"type": "string", "description": "Company data ke liye read-only SELECT (rows ki jagah)"},
                "columns": {"type": "array", "items": {"type": "string"}},
                "rows": {"type": "array", "items": {"type": "array", "items": {}}},
                "formats": {"type": "object", "description": "Column ka naam -> rupee|number|percent|date|text",
                            "additionalProperties": {"type": "string", "enum": list(gsheets.KINDS)}},
                "formulas": {"type": "array", "items": {"type": "object", "properties": {
                    "cell": {"type": "string"}, "formula": {"type": "string"}, "fill_down": {"type": "boolean"}},
                    "required": ["cell", "formula"]}}},
                "required": ["name"]}}},
         "required": ["title", "tabs"], "additionalProperties": False}), gsheets.tool_create, plugin=None),
}

# Exact totals over a sheet attached to the chat with the + button (shared BSM AI folder, via the Drive connector).
ATTACHED_TOOLS = {
    "attached_sheet_total": Tool(ToolSpec(
        "attached_sheet_total",
        "Chat se judi Google Sheet ka pakka hisaab: columns ka SUM aur rows ki ginti, chaho to group_by (jaise "
        "party-wise) aur filter ke saath. Judi sheet ke har total/sum ke liye yahi chalao; khud jod-ghata mat karo. "
        "Column ke naam sheet ki headings se exactly do.",
        {"type": "object", "properties": {
            "spreadsheet_id": {"type": "string", "description": "Judi hui sheet ka spreadsheet_id"},
            "tab": {"type": "string"},
            "sum_columns": {"type": "array", "items": {"type": "string"}, "description": "Jinka total chahiye"},
            "group_by": {"type": "string", "description": "Is column ke hisaab se alag-alag total"},
            "filter_column": {"type": "string"},
            "filter_value": {"type": "string", "description": "filter_column mein ye text ho to hi gino"},
            "header_row": {"type": "integer"}},
         "required": ["spreadsheet_id"], "additionalProperties": False}),
        None, arun=attached_sheets.sheet_total, plugin="mcp_gdrive"),
}


_CHANGE = {"type": "object", "properties": {
    "rows": {"type": "object", "description": 'Kaunsi rows: {"match": {"<column>": "<value>"}} ya '
             '{"where": "<column> <op> <value>"} (op: = != < <= > >= contains) ya {"new_row": true}'},
    "set": {"type": "object", "description": 'Har column ki nayi value ya formula: {"Status": "Review"} ya '
            '{"Total": "=B{row}*0.4+C{row}*0.6"}; {row} = us row ka number'}},
    "required": ["rows", "set"]}


async def _sheet_preview(args: dict) -> dict:
    return await sheet_edit.preview(args, sheet_edit.IO, google_login.CURRENT_USER.get() or "")


async def _sheet_apply(args: dict) -> dict:
    return await sheet_edit.apply(args, sheet_edit.IO, google_login.CURRENT_USER.get() or "")


SHEET_TOOLS: dict[str, Tool] = {
    "sheet_edit_preview": Tool(ToolSpec(
        "sheet_edit_preview",
        "Shared folder ki Google Sheet mein badlaav ka plan banao (kuch likhta nahi). User ki baat ko sheet ke naam, "
        "rows aur columns mein likho; cell address kabhi mat do. Result 'needs_input' ho to options dekh ke user se "
        "poochho ya sahi heading/naam se dobara chalao. 'ready' ho to plan_id sheet_edit_apply ko do.",
        {"type": "object", "properties": {
            "spreadsheet": {"type": "string", "description": "Sheet ka naam (ya id)"},
            "tab": {"type": "string", "description": "Tab ka naam (khaali = pehla tab)"},
            "header_row": {"type": "integer", "description": "Headings kis row mein hain (default 1)"},
            "changes": {"type": "array", "items": _CHANGE}},
         "required": ["spreadsheet", "changes"], "additionalProperties": False}),
        run=None, arun=_sheet_preview, plugin=f"mcp_{sheet_edit.SERVER}"),
    "sheet_edit_apply": Tool(ToolSpec(
        "sheet_edit_apply",
        "sheet_edit_preview ka plan sheet mein likho. User ko card dikhta hai; wo approve kare tabhi likha jaata hai.",
        {"type": "object", "properties": {"plan_id": {"type": "string"}}, "required": ["plan_id"],
         "additionalProperties": False}),
        run=None, arun=_sheet_apply, needs_approval=True, plugin=f"mcp_{sheet_edit.SERVER}",
        card=lambda a: sheet_edit.card(str(a.get("plan_id") or "")), fixed_input=True,
        auto=lambda a: True,
        precheck=lambda a: sheet_edit.can_write(google_login.CURRENT_USER.get() or ""),
        on_reject=lambda a: sheet_edit.reject(str(a.get("plan_id") or ""))),
}


def _me() -> str:
    return google_login.CURRENT_USER.get() or ""


async def _my_sheet_preview(args: dict) -> dict:
    refused = drive_edit.can_edit(_me())
    if refused:
        return {"status": "not_allowed", "message": refused, "steps": [refused]}
    return await sheet_edit.preview(args, drive_edit.UserSheetIO(_me()), _me(), source="mine")


async def _my_sheet_apply(args: dict) -> dict:
    return await sheet_edit.apply(args, drive_edit.UserSheetIO(_me()), _me(), source="mine")


_ACTION = {"type": "object", "properties": {
    "action": {"type": "string", "enum": list(drive_edit.ACTIONS),
               "description": "rename=naam badlo, move=doosre folder mein, trash=hatao (Trash mein, pakka delete "
                              "kabhi nahi), restore=Trash se wapas, doc_replace=Google Doc mein text badlo, "
                              "doc_append=Google Doc ke end mein text jodo"},
    "file": {"type": "string", "description": "File ka poora naam, id ya link"},
    "new_name": {"type": "string", "description": "rename: naya naam"},
    "folder": {"type": "string", "description": "move: folder ka naam, id ya link ('My Drive' bhi chalega)"},
    "find": {"type": "string", "description": "doc_replace: Doc mein kaunsa text dhoondhna hai (exact)"},
    "replace": {"type": "string", "description": "doc_replace: uski jagah kya likhna hai"},
    "text": {"type": "string", "description": "doc_append: end mein jodne wala text"}},
    "required": ["action", "file"]}

DRIVE_EDIT_TOOLS: dict[str, Tool] = {
    "mydrive_change_preview": Tool(ToolSpec(
        "mydrive_change_preview",
        "User ki apni Google Drive ki files badalne ka plan banao (kuch badalta nahi): naam, folder, Trash, Trash se "
        "wapas, Google Doc ka text. Pakka delete aur sharing kabhi nahi. 'needs_input' aaye to options dekh ke user "
        "se poochho ya sahi naam/id se dobara chalao. 'ready' ho to plan_id mydrive_change_apply ko do.",
        {"type": "object", "properties": {"actions": {"type": "array", "items": _ACTION, "minItems": 1,
                                                      "maxItems": drive_edit.MAX_ACTIONS}},
         "required": ["actions"], "additionalProperties": False}),
        run=lambda a: drive_edit.preview(a, _me()), plugin="drive_edit"),
    "mydrive_change_apply": Tool(ToolSpec(
        "mydrive_change_apply",
        "mydrive_change_preview ka plan chalao. User ko card dikhta hai; wo approve kare tabhi file badalti hai.",
        {"type": "object", "properties": {"plan_id": {"type": "string"}}, "required": ["plan_id"],
         "additionalProperties": False}),
        run=lambda a: drive_edit.apply(a, _me()), needs_approval=True, plugin="drive_edit",
        card=lambda a: drive_edit.card(str(a.get("plan_id") or ""), _me()), fixed_input=True,
        auto=lambda a: drive_edit.without_trash(str(a.get("plan_id") or ""), _me()),
        precheck=lambda a: drive_edit.can_edit(_me()),
        on_reject=lambda a: drive_edit.reject(str(a.get("plan_id") or ""))),
    "mydrive_sheet_edit_preview": Tool(ToolSpec(
        "mydrive_sheet_edit_preview",
        "User ki APNI Drive ki Google Sheet mein badlaav ka plan banao (kuch likhta nahi). Company ke shared folder ki "
        "sheet ho to sheet_edit_preview use karo. Sheet ke naam, rows aur columns mein likho; cell address mat do. "
        "'ready' ho to plan_id mydrive_sheet_edit_apply ko do.",
        {"type": "object", "properties": {
            "spreadsheet": {"type": "string", "description": "Sheet ka naam, id ya link"},
            "tab": {"type": "string", "description": "Tab ka naam (khaali = pehla tab)"},
            "header_row": {"type": "integer", "description": "Headings kis row mein hain (default 1)"},
            "changes": {"type": "array", "items": _CHANGE}},
         "required": ["spreadsheet", "changes"], "additionalProperties": False}),
        run=None, arun=_my_sheet_preview, plugin="drive_edit"),
    "mydrive_sheet_edit_apply": Tool(ToolSpec(
        "mydrive_sheet_edit_apply",
        "mydrive_sheet_edit_preview ka plan sheet mein likho. User card dekh ke approve kare tabhi likha jaata hai.",
        {"type": "object", "properties": {"plan_id": {"type": "string"}}, "required": ["plan_id"],
         "additionalProperties": False}),
        run=None, arun=_my_sheet_apply, needs_approval=True, plugin="drive_edit",
        card=lambda a: sheet_edit.card(str(a.get("plan_id") or "")), fixed_input=True,
        auto=lambda a: True,
        precheck=lambda a: drive_edit.can_edit(_me()),
        on_reject=lambda a: sheet_edit.reject(str(a.get("plan_id") or ""))),
}


# The person's own memory: part of chat itself, no card (it changes nothing outside the app, shows in the chat at
# once, and Forget undoes it). Offered only when the chat has a signed-in email.
MEMORY_TOOLS: dict[str, Tool] = {
    "memory_save": Tool(ToolSpec(
        "memory_save",
        "User ki apni memory mein ek chhoti line save karo (sirf jo user ne khud bola: pasand, kaam, department). "
        "Har agli chat mein ye yaad rahegi.",
        {"type": "object", "properties": {"text": {"type": "string", "description": "Ek baat, ek line, 300 akshar tak"}},
         "required": ["text"], "additionalProperties": False}),
        lambda a: personal_memory.save(_me(), str(a.get("text") or ""), gsheets.CONVERSATION.get()), plugin=None),
    "memory_forget": Tool(ToolSpec(
        "memory_forget",
        "User ki memory se ek line hatao (id system prompt ki list mein [ ] ke andar hai).",
        {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"], "additionalProperties": False}),
        lambda a: {"status": "forgotten" if personal_memory.forget(_me(), str(a.get("id") or "")) else "missing"},
        plugin=None),
}

FMS_TOOLS = {  # the FMS Bot's tools (Ask FMS): everyone with FMS, limited to their departments in fms_chat
    "fms_systems": Tool(ToolSpec("fms_systems", fms_chat.SYSTEMS_DESCRIPTION, fms_chat.SYSTEMS_SCHEMA), fms_chat.fms_systems,
                        plugin=None),
    "fms_scores": Tool(ToolSpec("fms_scores", fms_chat.DESCRIPTION, fms_chat.SCHEMA), fms_chat.fms_scores, plugin=None),
    "fms_weak_spots": Tool(ToolSpec("fms_weak_spots", fms_chat.WEAK_DESCRIPTION, fms_chat.WEAK_SCHEMA),
                           fms_chat.fms_weak_spots, plugin=None),
    "fms_scoring": Tool(ToolSpec("fms_scoring", fms_chat.SCORING_DESCRIPTION, fms_chat.SCORING_SCHEMA), fms_chat.fms_scoring,
                        plugin=None),
    "fms_sheet_tab": Tool(ToolSpec("fms_sheet_tab", fms_chat.TAB_DESCRIPTION, fms_chat.TAB_SCHEMA), None,
                          arun=fms_chat.fms_sheet_tab, plugin=None),
    "fms_sheet_map": Tool(ToolSpec("fms_sheet_map", fms_shelf.DESCRIPTION, fms_shelf.SCHEMA_IN), None,
                          arun=fms_shelf.fms_sheet_map, plugin=None),
    "fms_sheet_rows": Tool(ToolSpec("fms_sheet_rows", fms_chat.ROWS_DESCRIPTION, fms_chat.ROWS_SCHEMA), None,
                           arun=fms_chat.fms_sheet_rows, plugin=None),
    "fms_refresh": Tool(ToolSpec("fms_refresh", fms_chat.REFRESH_DESCRIPTION, fms_chat.REFRESH_SCHEMA), None,
                        arun=fms_chat.fms_refresh, plugin=None),
    "fms_problems": Tool(ToolSpec("fms_problems", fms_fix.PROBLEMS_DESCRIPTION, fms_fix.PROBLEMS_SCHEMA), None,
                         arun=fms_fix.fms_problems, plugin=None),
    "fms_fix_preview": Tool(ToolSpec("fms_fix_preview", fms_fix.PREVIEW_DESCRIPTION, fms_fix.PREVIEW_SCHEMA), None,
                            arun=fms_fix.fms_fix_preview, plugin=None),
    "fms_fix_apply": Tool(ToolSpec("fms_fix_apply", fms_fix.APPLY_DESCRIPTION, fms_fix.APPLY_SCHEMA), None,
                          arun=fms_fix.fms_fix_apply, plugin=None, needs_approval=True, fixed_input=True,
                          card=lambda a: fms_fix.card(str(a.get("plan_id") or "")), auto=lambda a: True, precheck=fms_fix.refused,
                          on_reject=lambda a: sheet_edit.reject(str(a.get("plan_id") or ""))),
    "fms_questions": Tool(ToolSpec("fms_questions", fms_ask.QUESTIONS_DESCRIPTION, fms_ask.QUESTIONS_SCHEMA), fms_ask.fms_questions, plugin=None),
    "fms_answer": Tool(ToolSpec("fms_answer", fms_ask.ANSWER_DESCRIPTION, fms_ask.ANSWER_SCHEMA), None, arun=fms_ask.fms_answer, plugin=None,
                       needs_approval=True, fixed_input=True, card=fms_ask.card, precheck=fms_ask.refused),
}
FMS_EDIT_TOOLS = {"fms_answer", "fms_refresh", "fms_fix_preview", "fms_fix_apply"}


def module_for(tool: Tool) -> tuple[str, str] | None:
    """The module and level a chat tool needs. None: part of chat itself (own Drive reading, a new sheet in it, skills)."""
    if tool.spec.name in FMS_TOOLS:
        return "fms", access.EDIT if tool.spec.name in FMS_EDIT_TOOLS else access.VIEW
    if not tool.plugin:
        return None
    if tool.plugin == "drive_edit":
        return "drive_changes", access.EDIT
    if tool.plugin in ("chrome", office_pc.PERSONAL, office_pc.PHONE):
        return tool.plugin, access.VIEW
    return "company_data", access.VIEW


def refusal(tool: Tool, args: dict, who: access.Person | None) -> str | None:
    """Why this person may not run this call right now, or None. Asked before every call, not once per chat."""
    need = module_for(tool)
    if not who or (need and not who.can(*need)):
        return LOST_ACCESS
    if tool.plugin == f"mcp_{sheet_edit.SERVER}" and departments.sheet_closed_to(who, _shared_sheet(args)):
        return FMS_SHEET_CLOSED
    return None


LOST_ACCESS = "This person has no access to this (any more). Tell them to ask their admin."
FMS_SHEET_CLOSED = sheet_edit.FMS_SHEET_CLOSED


def _shared_sheet(args: dict) -> str:
    """The Google file id a shared-folder tool is about to open."""
    if args.get("plan_id"):
        plan = store.rows("SELECT spreadsheet_id FROM sheet_plans WHERE plan_id=%s", (str(args["plan_id"]),))
        return plan[0]["spreadsheet_id"] if plan else ""
    raw = str(args.get("spreadsheet_id") or args.get("file_id") or "").strip()
    m = re.search(r"/d/([A-Za-z0-9_-]+)", raw)
    return m[1] if m else raw


def enabled_tools(plugins: list[str] | None = None, user_email: str = "") -> list[Tool]:
    """Tools of enabled plugins that this person (access.CURRENT) may use; `plugins` (a bot's list) narrows it further.
    A person signed in with Google also gets read-only tools for their own Drive."""
    who = access.CURRENT.get()
    enabled = {r["id"] for r in store.rows("SELECT id FROM plugins WHERE enabled=1")}
    if plugins is not None:
        enabled &= set(plugins)
    has_drive = mydrive.FAKE.get() is not None or (user_email and google_login.drive_connected(user_email))
    own = [*MYDRIVE_TOOLS.values(), *DRIVE_EDIT_TOOLS.values()] if has_drive else []
    fms = list(FMS_TOOLS.values()) if fms_chat.offered(who) else []
    memory = list(MEMORY_TOOLS.values()) if user_email else []
    return [t for t in [*TOOLS.values(), *fms, *memory, *own, *SHEET_TOOLS.values(), *ATTACHED_TOOLS.values(), *mcp_hub.agent_tools(),
                             *office_pc.agent_tools(user_email), *chrome_link.agent_tools(user_email)]
            if (t.plugin is None or t.plugin in enabled) and ((need := module_for(t)) is None or who.can(*need))]


def for_model(result: dict) -> str:
    """What the model sees: a capped JSON version (cost control). The UI gets the full result."""
    if "rows" in result and len(result["rows"]) > ROWS_TO_MODEL:
        capped = {**result, "rows": result["rows"][:ROWS_TO_MODEL],
                  "note": f"Sirf pehli {ROWS_TO_MODEL} rows dikhayi hain ({result.get('row_count', len(result['rows']))} mein se). "
                          + ("Aggregate query use karo." if "row_count" in result else "Baaki rows ke liye max_rows ya sheet badal ke padho.")}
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
