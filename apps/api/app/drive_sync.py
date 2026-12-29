"""Keeps Google Drive usable by the agent, through the gdrive MCP server.

  - Docs, PDFs and text files -> document search (doc_files / doc_chunks)
  - chosen Sheet tabs (FMS)   -> warehouse.sheet_<name> tables, so FMS
    questions are answered with SQL like ERP questions

Types for sheet columns come from Google's own values: a column is DATE
when its cells are date-formatted serial numbers, so dd/mm vs mm/dd never
matters. Cells that don't fit the column's type are kept in a <col>_text
companion column instead of being dropped.
"""

import asyncio
import hashlib
import json
import logging
import os
import re
import time
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

import psycopg

from psycopg import sql as psql

from . import db, mcp_hub, rag, store
from .config import APP_TZ
from .errors import ToolInputError

log = logging.getLogger("bsm.drive")

SERVER = "gdrive"
SYNC_MINUTES = float(os.getenv("DRIVE_SYNC_MINUTES", "15"))
DOC_TYPES = {"Google Doc", "PDF", "Text", "Markdown"}
MAX_DOCS = 300
MAX_SHEET_ROWS = 50_000
TYPE_SHARE = 0.9  # a column is DATE/NUMERIC when 90% of its filled cells are
SERIAL_EPOCH = datetime(1899, 12, 30)
DATE_LIKE = re.compile(r"\d{1,4}[/\-.]\d{1,2}[/\-.]\d{1,4}|\d{1,2}[ -][A-Za-z]{3,9}[ -,]+\d{2,4}|[A-Za-z]{3,9} \d{1,2},? \d{4}")
RESERVED = {
    "all", "analyse", "analyze", "and", "any", "array", "as", "asc", "both", "by", "case", "cast", "check", "collate",
    "column", "constraint", "create", "current_date", "current_time", "current_user", "default", "desc", "distinct",
    "do", "else", "end", "except", "false", "fetch", "for", "foreign", "from", "grant", "group", "having", "in",
    "intersect", "into", "is", "lateral", "leading", "limit", "not", "null", "offset", "on", "only", "or", "order",
    "placing", "primary", "references", "returning", "select", "session_user", "some", "symmetric", "table", "then",
    "to", "trailing", "true", "union", "unique", "user", "using", "variadic", "when", "where", "window", "with",
}

_lock = asyncio.Lock()


def connected() -> bool:
    s = mcp_hub.SERVERS.get(SERVER)
    return bool(s and s.client)


def _plugin_on() -> bool:
    r = store.rows("SELECT enabled FROM plugins WHERE id=%s", (f"mcp_{SERVER}",))
    return bool(r and r[0]["enabled"])


def configs() -> list[dict]:
    return store.get_setting("sheet_syncs", [])


def statuses() -> dict:
    return store.get_setting("sheet_sync_status", {})


def _set_status(table: str, value: dict | None) -> None:
    st = statuses()
    if value is None:
        st.pop(table, None)
    else:
        st[table] = value
    store.set_setting("sheet_sync_status", st)


# ---- documents ------------------------------------------------------------

async def sync_docs() -> dict:
    listing = await mcp_hub.call(SERVER, "drive_list", {"limit": 500})
    files = [f for f in listing.get("files", []) if f.get("type") in DOC_TYPES][:MAX_DOCS]
    known = rag.drive_hashes()
    updated, errors = 0, []
    for f in files:
        h = hashlib.sha256(f"{rag.CHUNKER_VERSION}|{f['modified']}".encode()).hexdigest()
        if known.get(f["id"]) == h:
            continue
        try:
            doc = await mcp_hub.call(SERVER, "drive_read_file", {"file_id": f["id"], "max_chars": 200_000})
        except ToolInputError as e:
            errors.append(f"{f['name']}: {e}")
            continue
        await asyncio.to_thread(rag.upsert_drive_doc, f["id"], f["name"], doc.get("text", ""), h,
                                f.get("link", ""), f.get("path", ""))
        updated += 1
    gone = set(known) - {f["id"] for f in files}
    await asyncio.to_thread(rag.remove_drive_docs, gone)
    if updated:
        try:
            await asyncio.to_thread(rag.embed_missing)
        except Exception as e:  # search still works keyword-only
            log.warning("Drive docs embeddings skip: %s", e)
    return {"files": len(files), "updated": updated, "removed": len(gone), "errors": errors[:10]}


# ---- sheets -> warehouse tables -------------------------------------------

def table_name(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    slug = slug[6:] if slug.startswith("sheet_") else slug
    if not slug:
        raise ValueError("Give the table a name, e.g. 'fms'")
    return f"sheet_{slug}"[:40]


def _letters(i: int) -> str:
    s, n = "", i + 1
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _column_names(headers: list[str]) -> list[str]:
    out, seen = [], {"sheet_row"}
    for i, h in enumerate(headers):
        base = re.sub(r"[^a-z0-9]+", "_", str(h).lower()).strip("_")[:50] or f"col_{_letters(i).lower()}"
        if base[0].isdigit():
            base = f"c_{base}"
        if base in RESERVED:
            base = f"{base}_"
        name, n = base, 2
        while name in seen or f"{name}_text" in seen:
            name, n = f"{base}_{n}", n + 1
        seen.add(name)
        out.append(name)
    return out


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _infer(pairs: list[tuple[str, object]]) -> tuple[str, int]:
    """(type, cells that don't fit) for one column's (formatted, raw) values."""
    filled = [(f, r) for f, r in pairs if str(f).strip() != ""]
    if not filled:
        return "TEXT", 0
    if all(isinstance(r, bool) for _, r in filled):
        return "BOOLEAN", 0
    dates = [r for f, r in filled if _is_num(r) and DATE_LIKE.search(str(f))]
    if len(dates) >= TYPE_SHARE * len(filled):
        kind = "TIMESTAMP" if any(float(r) % 1 for r in dates) else "DATE"
        return kind, len(filled) - len(dates)
    nums = [r for f, r in filled if _is_num(r)]
    if len(nums) >= TYPE_SHARE * len(filled):
        return "NUMERIC", len(filled) - len(nums)
    return "TEXT", 0


def _convert(kind: str, f, r):
    if str(f).strip() == "":
        return None
    if kind == "TEXT":
        return str(f)
    if kind == "BOOLEAN":
        return bool(r) if isinstance(r, bool) else None
    if not _is_num(r):
        return None
    if kind == "DATE":
        return (SERIAL_EPOCH + timedelta(days=int(float(r)))).date() if DATE_LIKE.search(str(f)) else None
    if kind == "TIMESTAMP":
        return SERIAL_EPOCH + timedelta(days=float(r)) if DATE_LIKE.search(str(f)) else None
    try:
        return Decimal(str(r))
    except InvalidOperation:
        return None


def build_table(fmt: dict, raw: dict) -> tuple[list[dict], list[list]]:
    """Columns (with types) and rows for a sheet tab, from its formatted and raw reads."""
    headers = fmt["columns"]
    names = _column_names(headers)
    frows, rrows = fmt["rows"], raw["rows"]
    width = len(headers)
    pad = lambda row: (list(row) + [""] * width)[:width]  # noqa: E731
    frows = [pad(r) for r in frows]
    rrows = [pad(r) for r in rrows] + [[""] * width] * max(0, len(frows) - len(rrows))
    keep = [i for i, r in enumerate(frows) if any(str(v).strip() for v in r)]

    columns: list[dict] = []
    for c in range(width):
        pairs = [(frows[i][c], rrows[i][c]) for i in keep]
        kind, misfits = _infer(pairs)
        columns.append({"name": names[c], "header": str(headers[c]), "letter": _letters(c), "type": kind,
                        "index": c, "text_copy": misfits > 0})

    out_rows = []
    for i in keep:
        row = [fmt["first_row"] + i]
        for col in columns:
            f, r = frows[i][col["index"]], rrows[i][col["index"]]
            row.append(_convert(col["type"], f, r))
            if col["text_copy"]:
                row.append(str(f) if str(f).strip() else None)
        out_rows.append(row)
    return columns, out_rows


def _write_table(table: str, columns: list[dict], rows: list[list], comment: str) -> None:
    ident = psql.Identifier(db.WAREHOUSE), psql.Identifier(table)
    defs = [psql.SQL("sheet_row INTEGER")]
    names = [psql.Identifier("sheet_row")]
    for c in columns:
        defs.append(psql.SQL("{} {}").format(psql.Identifier(c["name"]), psql.SQL(c["type"])))
        names.append(psql.Identifier(c["name"]))
        if c["text_copy"]:
            defs.append(psql.SQL("{} TEXT").format(psql.Identifier(c["name"] + "_text")))
            names.append(psql.Identifier(c["name"] + "_text"))
    with db.connection() as con:  # one transaction: readers see the old table or the new one
        db.lock_tables(con)
        con.execute(psql.SQL("DROP TABLE IF EXISTS {}.{}").format(*ident))
        con.execute(psql.SQL("CREATE TABLE {}.{} ({})").format(*ident, psql.SQL(", ").join(defs)))
        with con.cursor().copy(psql.SQL("COPY {}.{} ({}) FROM STDIN").format(
                *ident, psql.SQL(", ").join(names))) as copy:
            for r in rows:
                copy.write_row(r)
        con.execute(psql.SQL("COMMENT ON TABLE {}.{} IS {}").format(*ident, psql.Literal(comment)))
        db.grant_table(con, table)


async def sync_sheet(cfg: dict) -> dict:
    table = cfg["table"]
    args = {"spreadsheet_id": cfg["spreadsheet_id"], "tab": cfg.get("tab", ""),
            "header_row": int(cfg.get("header_row", 1)), "max_rows": MAX_SHEET_ROWS}
    try:
        fmt = await mcp_hub.call(SERVER, "sheet_read", args)
        raw = await mcp_hub.call(SERVER, "sheet_read", {**args, "raw": True})
        columns, rows = await asyncio.to_thread(build_table, fmt, raw)
        comment = f"Google Sheet '{fmt['spreadsheet']}' / tab '{fmt['tab']}' (synced from Drive)"
        await asyncio.to_thread(_write_table, table, columns, rows, comment)
        status = {"spreadsheet": fmt["spreadsheet"], "spreadsheet_id": cfg["spreadsheet_id"], "tab": fmt["tab"],
                  "header_row": fmt["header_row"], "rows": len(rows), "truncated": fmt.get("truncated", False),
                  "columns": [{k: c[k] for k in ("name", "header", "letter", "type", "text_copy")} for c in columns],
                  "synced_at": time.time(), "error": ""}
    except (ToolInputError, ValueError, KeyError, psycopg.Error) as e:
        old = statuses().get(table, {})
        status = {**old, "spreadsheet_id": cfg["spreadsheet_id"], "tab": cfg.get("tab", ""), "error": str(e)[:300],
                  "failed_at": time.time()}
    _set_status(table, status)
    return status


async def sync_sheets(spreadsheet_id: str | None = None) -> dict:
    out = {}
    for cfg in configs():
        if spreadsheet_id and cfg["spreadsheet_id"] != spreadsheet_id:
            continue
        st = await sync_sheet(cfg)
        out[cfg["table"]] = {"rows": st.get("rows"), "error": st.get("error", "")}
    return out


async def sync_all() -> dict:
    if not connected():
        raise ToolInputError("Google Drive is not connected. Check its status on the Connectors page.")
    async with _lock:
        started = time.time()
        result: dict = {"at": started}
        try:
            result["docs"] = await sync_docs()
        except ToolInputError as e:
            result["docs"] = {"error": str(e)}
        result["sheets"] = await sync_sheets()
        result["seconds"] = round(time.time() - started, 1)
        store.set_setting("drive_sync", result)
        return result


def add_config(spreadsheet_id: str, tab: str, name: str, header_row: int = 1) -> dict:
    table = table_name(name)
    if table in {"sheet_row"}:
        raise ValueError("That name cannot be used")
    taken = db.rows("SELECT 1 FROM information_schema.tables WHERE table_schema=%s AND table_name=%s",
                    (db.WAREHOUSE, table))
    cfgs = configs()
    if taken and table not in {c["table"] for c in cfgs}:
        raise ValueError(f"Table '{table}' already exists (ERP data). Pick another name.")
    same = next((c for c in cfgs if c["table"] == table), None)
    if same and (same["spreadsheet_id"], same.get("tab")) != (spreadsheet_id, tab):
        raise ValueError(f"'{table}' is already used for another sheet. Pick another name, or remove that one first.")
    cfg = {"table": table, "spreadsheet_id": spreadsheet_id, "tab": tab, "header_row": max(1, int(header_row))}
    store.set_setting("sheet_syncs", [c for c in cfgs if c["table"] != table] + [cfg])
    return cfg


def remove_config(table: str) -> bool:
    cfgs = configs()
    if table not in {c["table"] for c in cfgs}:
        return False
    store.set_setting("sheet_syncs", [c for c in cfgs if c["table"] != table])
    _set_status(table, None)
    with db.connection() as con:
        db.lock_tables(con)
        con.execute(psql.SQL("DROP TABLE IF EXISTS {}.{}").format(psql.Identifier(db.WAREHOUSE), psql.Identifier(table)))
    return True


async def _after_write(server_id: str, tool: str, args: dict) -> None:
    """A sheet was written after approval: refresh its tables so the next answer sees the change."""
    if server_id != SERVER or not tool.startswith("sheet_"):
        return
    try:
        await sync_sheets(args.get("spreadsheet_id"))
    except Exception as e:
        log.warning("Sheet resync after write fail: %s", e)


mcp_hub.AFTER_WRITE.append(_after_write)


async def _read_books() -> None:
    """Every tab, column and formula of the FMS sheets, a few sheets per cycle."""
    from . import fms_shelf
    try:
        await fms_shelf.read_due()
    except Exception as e:  # noqa: BLE001 - the next cycle tries again
        log.warning("FMS sheets not read through: %s", e)


async def loop() -> None:
    """Background sync every SYNC_MINUTES while the server runs."""
    await asyncio.sleep(3)
    while True:
        if connected() and _plugin_on():
            try:
                await sync_all()
            except Exception as e:
                log.warning("Drive sync fail: %s", e)
        try:  # department scores read their own sheets (shared folder or the admin's own Drive)
            from . import departments
            await departments.sync_master()  # the company's system list, when one is connected
            try:
                await departments.by_itself()  # new systems and tabs: found and connected, a few per cycle
            except Exception as e:  # the scores of the connected ones must not wait for it
                log.warning("New FMS sheets not looked through: %s", e)
            await departments.refresh_all()
            await departments.learn_methods()  # rules and formulas, a few systems per cycle
            await departments.match_scores()  # the sheets' own scores against BSM AI's, a few per cycle
        except Exception as e:
            log.warning("Department refresh fail: %s", e)
        await asyncio.gather(asyncio.sleep(max(1.0, SYNC_MINUTES) * 60), _read_books())  # in the pause: the scores never wait for it


# ---- what the agent is told -----------------------------------------------

# This goes with every question, so the columns of all sheets together get this much room; sql_describe has the rest.
COLUMNS_CHARS = 24_000


def _column_line(c: dict) -> str:
    kind = "" if c["type"] == "TEXT" else f" {c['type']}"
    plain = re.sub(r"[^a-z0-9]+", "_", str(c["header"]).lower()).strip("_")
    told = not str(c["header"]).strip() or plain and re.fullmatch(rf"{re.escape(plain[:50])}(_\d+)?_?", c["name"])
    return f"{c['name']}{kind}" + ("" if told else f" [\"{c['header']}\"]")


def read_note(sql: str) -> dict:
    """The synced sheet tables a query names: which sheet, how many rows, when it was read. Told with the result and not in
    the instructions: a time that changes with every sync there makes Claude read all its chats again at full price."""
    named = set(re.findall(r"\bsheet_\w+", sql.lower()))
    if not named:
        return {}
    out = {}
    for table, s in statuses().items():
        if table in named and s.get("synced_at"):
            when = datetime.fromtimestamp(s["synced_at"], ZoneInfo(APP_TZ)).strftime("%d/%m %H:%M")
            out[table] = {"sheet": f"{s.get('spreadsheet')} / {s.get('tab')}", "rows": s.get("rows"), "read_at": when,
                          **({"last_read_failed": s["error"][:150]} if s.get("error") else {})}
    return out


def prompt_section(hidden: set[str] = frozenset()) -> str:
    """The synced sheets' tables and columns; `hidden` tables are left out. The same text until a sheet's columns change."""
    st = statuses()
    if not st:
        return ""
    lines = ["Google Sheet tables (warehouse schema; Google Drive se sync hoti hain). Columns sheet ke order mein; jahan type nahi "
             "likha wo TEXT hai; [\"...\"] = sheet ki heading, jab naam se alag ho. Har table mein sheet_row INTEGER (sheet ki row "
             "number) bhi hai. DATE/NUMERIC column mein jo cells us type ke nahi the wo <naam>_text column mein hote hain (sirf "
             "zaroorat pe banta hai: sql_describe batata hai). Sheet kab padhi gayi aur kitni rows: har result ke 'sheets' mein."]
    room = COLUMNS_CHARS
    for table, s in st.items():
        if not s.get("columns") or table in hidden:
            continue
        cols = ", ".join(_column_line(c) for c in s["columns"])
        room -= len(cols)
        if room < 0:
            cols = f"{len(s['columns'])}, pehle sql_describe se dekho"
        lines.append(f"- {table} <- '{s.get('spreadsheet')}' / tab '{s.get('tab')}' (spreadsheet_id={s.get('spreadsheet_id')}). "
                     f"Columns: {cols}")
    lines.append("Sheet mein likhna ho to sheet_edit_preview (sheet ka naam, rows aur column heading do), "
                 "phir uska plan_id sheet_edit_apply ko.")
    return "\n".join(lines)


def share_email() -> str:
    raw = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    if not raw:
        return ""
    try:
        import base64

        info = json.loads(raw if raw.startswith("{") else base64.b64decode(raw).decode("utf-8"))
        return str(info.get("client_email", ""))
    except (ValueError, json.JSONDecodeError):
        return ""
