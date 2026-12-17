"""New Google Sheets in the signed-in person's own Drive, and CSV files, for reports.

- Uses that person's Google access with the drive.file scope: the app can only create files and touch
  the files it created, never the rest of their Drive.
- Rows from the database are written by the server, never copied by the model, so the numbers match.
- Data cells are sent as typed values (a party named "=ABC" stays text); formulas only come from the
  explicit `formulas` field.
"""

import csv
import io
import json
import logging
import re
import time
import uuid
from contextvars import ContextVar
from datetime import date, datetime
from pathlib import Path

import psycopg
import requests

from . import auth, db, google_login, store
from .errors import ToolInputError

SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"
DRIVE_FILES = "https://www.googleapis.com/drive/v3/files"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,name,webViewLink"
GSHEET = "application/vnd.google-apps.spreadsheet"
TIMEOUT = 60
ROW_LIMIT = 10_000       # rows per tab (and per CSV)
MAX_TABS = 10
MAX_CELLS = 200_000
MAX_COLUMNS = 200
MAX_FORMULAS = 50
CHUNK = 2_000            # rows per write request
RUPEE = "[$₹]#,##,##0.00"
NUMBER = "#,##,##0.##"
PERCENT = "0.0%"
DATE = "dd-mm-yyyy"
KINDS = ("rupee", "number", "percent", "date", "text")
HEADER_FILL = {"red": 0.91, "green": 0.93, "blue": 0.97}
RELOGIN = ("Google Sheet banane ke liye ek baar dobara Google se login karo (nayi file banane ki permission "
           "chahiye). Login ke baad wahi sawaal phir poochho.")
MONEY_WORDS = re.compile(r"amount|amt|balance|bal\b|rate|price|value|total|outstanding|due|paid|payment|sales|"
                         r"purchase|cost|rs\b|inr|₹|rupee", re.I)
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}(T[\d:.]+)?$")
PLAIN_NUMBER = re.compile(r"^-?(0|[1-9]\d*)(\.\d+)?$")
A1 = re.compile(r"^([A-Z]{1,3})([1-9]\d*)$")
SHEET_EPOCH = date(1899, 12, 30)
CONVERSATION: ContextVar[str] = ContextVar("bsm_sheet_conversation", default="")  # set per chat run


log = logging.getLogger(__name__)


class SheetError(ToolInputError):
    """A Hinglish message safe to show to the person."""


# ---- Google -------------------------------------------------------------------------------

def _http(email: str, method: str, url: str, *, json: dict | None = None, data: bytes | None = None,
          headers: dict | None = None) -> dict:
    """The only place that talks to Google (tests replace it)."""
    try:
        token = google_login.access_token(email)
    except google_login.GoogleError as e:
        raise SheetError(str(e))
    r = requests.request(method, url, json=json, data=data, timeout=TIMEOUT,
                         headers={"authorization": f"Bearer {token}", **(headers or {})})
    off = google_login.api_off_message(r.text) if r.status_code == 403 else None
    if off:
        raise SheetError(off)
    if r.status_code in (401, 403):
        raise SheetError(RELOGIN)
    if r.status_code == 429:
        raise SheetError("Google abhi busy hai (bahut saari requests). Ek minute baad dobara try karo.")
    if r.status_code >= 300:
        reason = google_login.google_reason(r.text)
        log.warning("Google %s %s -> %s: %s", method, url.split("?")[0], r.status_code, reason)
        raise SheetError(f"Google ne mana kiya ({r.status_code}): {reason[:300]}")
    return r.json() if r.text else {}


def _ready(email: str) -> None:
    if not email:
        raise SheetError("Google Sheet sirf Google se login kiye user ke liye banti hai. CSV download kar sakte ho.")
    if not google_login.can_create_files(email):
        raise SheetError(RELOGIN)


# ---- values -------------------------------------------------------------------------------

def _as_date(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, str) and ISO_DATE.match(v):
        try:
            return date.fromisoformat(v[:10])
        except ValueError:
            return None
    return None


def _normalize(rows: list[list], width: int) -> list[list]:
    """Rows padded to the header; ISO dates and plain-number text in a column made typed."""
    rows = [(list(r) + [None] * width)[:width] for r in rows]
    for c in range(width):
        col = [r[c] for r in rows if r[c] not in (None, "")]
        if col and all(_as_date(v) for v in col):
            for r in rows:
                r[c] = _as_date(r[c]) if r[c] not in (None, "") else None
        elif col and all(isinstance(v, str) and PLAIN_NUMBER.match(v) for v in col) \
                and not any(len(v) > 1 and v.lstrip("-").startswith("0") and "." not in v for v in col):
            for r in rows:
                if isinstance(r[c], str) and r[c]:
                    r[c] = float(r[c]) if "." in r[c] else int(r[c])
    return rows


def cell(v) -> dict:
    """A Sheets ExtendedValue. Text always stays text, whatever it starts with."""
    if v is None or v == "":
        return {}
    if isinstance(v, bool):
        return {"boolValue": v}
    if isinstance(v, (int, float)):
        return {"numberValue": v}
    d = _as_date(v) if isinstance(v, (date, datetime)) else None
    if d is not None:
        return {"numberValue": (d - SHEET_EPOCH).days}
    return {"stringValue": str(v)}


def guess_format(column: str, values: list) -> str:
    seen = [v for v in values if v not in (None, "")]
    if seen and all(isinstance(v, (date, datetime)) for v in seen):
        return "date"
    if seen and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in seen):
        return "rupee" if MONEY_WORDS.search(column.replace("_", " ")) else "number"
    return "text"


def csv_bytes(columns: list[str], rows: list[list]) -> bytes:
    """UTF-8 with BOM (Excel then shows Hindi and ₹), numbers bare, dates dd-mm-yyyy, no formula injection."""
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(columns)
    for r in _normalize(rows, len(columns)):
        line = []
        for v in r:
            if v is None:
                line.append("")
            elif isinstance(v, (date, datetime)):
                line.append(v.strftime("%d-%m-%Y"))
            elif isinstance(v, float) and v.is_integer():
                line.append(str(int(v)))
            elif isinstance(v, (int, float)):
                line.append(str(v))
            else:
                s = str(v)
                line.append("'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s)
        w.writerow(line)
    return ("﻿" + out.getvalue()).encode("utf-8")


# ---- building tabs ------------------------------------------------------------------------

def sql_rows(sql: str) -> tuple[list[str], list[list], bool]:
    """A read-only query on company data, up to ROW_LIMIT rows: (columns, rows, truncated)."""
    sql = str(sql or "").strip().rstrip(";").strip()
    if not re.match(r"(?is)^(select|with)\b", sql) or ";" in sql:
        raise SheetError("Sheet ke liye sirf ek SELECT ya WITH query chal sakti hai.")
    if auth.dept_sql_blocked(sql, google_login.CURRENT_USER.get() or ""):
        raise SheetError(auth.DEPT_REFUSED)
    try:
        return db.run_readonly(sql, ROW_LIMIT)
    except PermissionError as e:
        raise SheetError(str(e)) from e
    except psycopg.Error as e:
        msg = (getattr(getattr(e, "diag", None), "message_primary", None) or str(e)).strip()
        raise SheetError(f"SQL error: {msg}") from e


def _tab_name(name, i: int, used: set[str]) -> str:
    base = re.sub(r"[\[\]:*?/\\']", " ", str(name or "")).strip()[:90] or f"Sheet{i + 1}"
    out, n = base, 2
    while out.lower() in used:
        out, n = f"{base} {n}", n + 1
    used.add(out.lower())
    return out


def _col_index(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def _formulas(items, nrows: int, ncols: int) -> list[tuple[int, int, str]]:
    """(row index, column index, formula); fill_down copies a formula to every data row below it."""
    if not items:
        return []
    if not isinstance(items, list) or len(items) > MAX_FORMULAS:
        raise SheetError(f"Ek tab mein max {MAX_FORMULAS} formulas de sakte ho.")
    out = []
    for f in items:
        m = A1.match(str((f or {}).get("cell", "")).strip().upper())
        formula = str((f or {}).get("formula", "")).strip()
        if not m or not formula.startswith("="):
            raise SheetError("Formula ke liye 'cell' (jaise C2) aur '=' se shuru hone wala 'formula' do.")
        col, row = _col_index(m.group(1)), int(m.group(2)) - 1
        if col >= MAX_COLUMNS or row > nrows + 50:
            raise SheetError(f"Formula ki cell {m.group(0)} data se bahut door hai.")
        out.append((row, col, formula))
        if f.get("fill_down"):
            base = row + 1
            for r in range(row + 1, nrows + 1):
                moved = re.sub(r"(?<![A-Z$])(\$?[A-Z]{1,3})" + str(base) + r"(?!\d)", lambda x: x.group(1) + str(r + 1),
                               formula)
                out.append((r, col, moved))
    return out


def build_tabs(tabs) -> list[dict]:
    """Checks the model's sheet spec and fills SQL tabs: [{name, columns, rows, formats, formulas, truncated}]."""
    if not isinstance(tabs, list) or not tabs:
        raise SheetError("Kam se kam ek tab do.")
    if len(tabs) > MAX_TABS:
        raise SheetError(f"Ek sheet mein max {MAX_TABS} tabs ho sakte hain.")
    used: set[str] = set()
    out, cells = [], 0
    for i, t in enumerate(tabs):
        t = t if isinstance(t, dict) else {}
        has_sql, has_rows = bool(t.get("sql")), t.get("rows") is not None or t.get("columns") is not None
        if has_sql == has_rows:
            raise SheetError("Har tab mein ya to 'sql' do ya 'columns' + 'rows', dono nahi.")
        truncated = False
        if has_sql:
            columns, rows, truncated = sql_rows(t["sql"])
        else:
            columns, rows = t.get("columns") or [], t.get("rows") or []
            if not isinstance(columns, list) or not isinstance(rows, list) or not all(isinstance(r, list) for r in rows):
                raise SheetError("'columns' ek list aur 'rows' list-of-lists honi chahiye.")
            if len(rows) > ROW_LIMIT:
                rows, truncated = rows[:ROW_LIMIT], True
        columns = [str(c) for c in columns][:MAX_COLUMNS]
        if not columns:
            raise SheetError("Tab mein kam se kam ek column chahiye.")
        rows = _normalize(rows, len(columns))
        cells += (len(rows) + 1) * len(columns)
        if cells > MAX_CELLS:
            raise SheetError(f"Sheet bahut badi hai (max {MAX_CELLS:,} cells). Report ko chhota karo ya filter lagao.")
        given = t.get("formats") if isinstance(t.get("formats"), dict) else {}
        formats = []
        for c, name in enumerate(columns):
            kind = str(given.get(name, "")).lower()
            formats.append(kind if kind in KINDS else guess_format(name, [r[c] for r in rows]))
        out.append({"name": _tab_name(t.get("name"), i, used), "columns": columns, "rows": rows, "formats": formats,
                    "formulas": _formulas(t.get("formulas"), len(rows), len(columns)), "truncated": truncated})
    return out


# ---- writing ------------------------------------------------------------------------------

def _range(sid: int, r0: int, r1: int, c0: int, c1: int) -> dict:
    return {"sheetId": sid, "startRowIndex": r0, "endRowIndex": r1, "startColumnIndex": c0, "endColumnIndex": c1}


def _number_format(kind: str) -> dict | None:
    return {"rupee": {"type": "CURRENCY", "pattern": RUPEE}, "number": {"type": "NUMBER", "pattern": NUMBER},
            "percent": {"type": "PERCENT", "pattern": PERCENT}, "date": {"type": "DATE", "pattern": DATE}}.get(kind)


def _requests(sid: int, tab: dict) -> tuple[list[list[dict]], list[dict]]:
    """(data requests in chunks, formatting + formula requests) for one tab."""
    cols, rows = tab["columns"], tab["rows"]
    table = [[{"userEnteredValue": cell(c)} for c in cols]] + [[{"userEnteredValue": cell(v)} for v in r] for r in rows]
    chunks = []
    for start in range(0, len(table), CHUNK):
        chunks.append([{"updateCells": {"start": {"sheetId": sid, "rowIndex": start, "columnIndex": 0},
                                        "rows": [{"values": r} for r in table[start:start + CHUNK]],
                                        "fields": "userEnteredValue"}}])
    n, w = len(rows) + 1, len(cols)
    last = [
        {"repeatCell": {"range": _range(sid, 0, 1, 0, w), "fields": "userEnteredFormat(textFormat,backgroundColor)",
                        "cell": {"userEnteredFormat": {"textFormat": {"bold": True}, "backgroundColor": HEADER_FILL}}}},
    ]
    for c, kind in enumerate(tab["formats"]):
        fmt = _number_format(kind)
        if fmt and rows:
            last.append({"repeatCell": {"range": _range(sid, 1, n, c, c + 1), "fields": "userEnteredFormat.numberFormat",
                                        "cell": {"userEnteredFormat": {"numberFormat": fmt}}}})
    for r, c, formula in tab["formulas"]:
        last.append({"updateCells": {"start": {"sheetId": sid, "rowIndex": r, "columnIndex": c},
                                     "rows": [{"values": [{"userEnteredValue": {"formulaValue": formula}}]}],
                                     "fields": "userEnteredValue"}})
    last.append({"setBasicFilter": {"filter": {"range": _range(sid, 0, n, 0, w)}}})
    last.append({"autoResizeDimensions": {"dimensions": {"sheetId": sid, "dimension": "COLUMNS",
                                                         "startIndex": 0, "endIndex": w}}})
    return chunks, last


def _record(email: str, title: str, url: str, spreadsheet_id: str, conversation_id: str, tabs: list[dict]) -> None:
    store.execute("INSERT INTO sheets_made (id, user_email, title, url, spreadsheet_id, conversation_id, tabs, created_at) "
                  "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                  (uuid.uuid4().hex[:12], email.lower(), title, url, spreadsheet_id, conversation_id,
                   json.dumps(tabs), time.time()))


def create(email: str, title: str, tabs: list[dict], conversation_id: str = "") -> dict:
    """A new formatted Google Sheet in this person's Drive: {url, spreadsheet_id, title, tabs}."""
    _ready(email)
    title = re.sub(r"\s+", " ", str(title or "")).strip()[:100] or "BSM AI report"
    built = build_tabs(tabs)
    body = {"properties": {"title": title},  # no locale: Google refuses "en_IN"; formats set ₹ and dates
            "sheets": [{"properties": {"title": t["name"], "gridProperties": {
                "rowCount": max(len(t["rows"]) + 1, max([f[0] + 1 for f in t["formulas"]] or [0]), 2),
                "columnCount": max(len(t["columns"]), max([f[1] + 1 for f in t["formulas"]] or [0])),
                "frozenRowCount": 1}}} for t in built]}
    made = _http(email, "POST", SHEETS, json=body)
    sid, url = made.get("spreadsheetId", ""), made.get("spreadsheetUrl", "")
    ids = [s["properties"].get("sheetId", 0) for s in made.get("sheets", [])]
    try:
        final = []
        for gid, t in zip(ids, built):
            chunks, last = _requests(gid, t)
            for reqs in chunks:
                _http(email, "POST", f"{SHEETS}/{sid}:batchUpdate", json={"requests": reqs})
            final += last
        if final:
            _http(email, "POST", f"{SHEETS}/{sid}:batchUpdate", json={"requests": final})
    except SheetError:
        try:  # don't leave a half-made sheet in their Drive (Trash, so it can still be found)
            _http(email, "PATCH", f"{DRIVE_FILES}/{sid}", json={"trashed": True})
        except SheetError:
            log.warning("could not trash half-made sheet %s", sid)
        raise
    summary = [{"name": t["name"], "rows": len(t["rows"]), "truncated": t["truncated"]} for t in built]
    _record(email, title, url, sid, conversation_id, summary)
    return {"url": url, "spreadsheet_id": sid, "title": title, "tabs": summary}


def from_file(email: str, data: bytes, name: str, mime: str, conversation_id: str = "") -> dict:
    """An Excel/CSV file turned into a Google Sheet in this person's Drive: {url, spreadsheet_id, title}."""
    _ready(email)
    title = Path(name or "Report").stem[:100] or "Report"
    boundary = "bsm" + uuid.uuid4().hex
    meta = json.dumps({"name": title, "mimeType": GSHEET}).encode()
    body = (f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode() + meta
            + f"\r\n--{boundary}\r\nContent-Type: {mime or 'application/octet-stream'}\r\n\r\n".encode() + data
            + f"\r\n--{boundary}--".encode())
    made = _http(email, "POST", UPLOAD, data=body, headers={"content-type": f"multipart/related; boundary={boundary}"})
    url = made.get("webViewLink") or f"https://docs.google.com/spreadsheets/d/{made.get('id', '')}/edit"
    _record(email, title, url, made.get("id", ""), conversation_id, [])
    return {"url": url, "spreadsheet_id": made.get("id", ""), "title": title}


def tool_create(args: dict) -> dict:
    """The agent's mydrive_create_sheet tool, for the person it is working for."""
    out = create(google_login.CURRENT_USER.get(), args.get("title", ""), args.get("tabs"), CONVERSATION.get())
    return {"kind": "sheet", **out,
            "note": "Sheet user ki Drive mein ban gayi. Link chat mein button ki tarah dikhta hai; jawab mein sirf batao "
                    "kya-kya daala (tabs, rows). Jo tab 'truncated' hai usme pehli "
                    f"{ROW_LIMIT:,} rows hi aayi hain, ye bhi batao."}
