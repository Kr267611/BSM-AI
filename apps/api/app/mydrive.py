"""The signed-in person's own Google Drive, read-only, for the agent.

Every call uses that person's Google access (google_login.access_token), so
the agent sees exactly what they can see in Drive, nothing more. Totals are
computed here in Python, never by the model.
"""

import io
import re
from decimal import Decimal, InvalidOperation

import requests

from . import google_login
from .errors import ToolInputError

DRIVE = "https://www.googleapis.com/drive/v3"
SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"
GSHEET = "application/vnd.google-apps.spreadsheet"
GDOC = "application/vnd.google-apps.document"
PDF = "application/pdf"
KINDS = {"sheet": GSHEET, "doc": GDOC, "pdf": PDF}
TIMEOUT = 30
MAX_ROWS = 200          # rows handed back by mydrive_read
MAX_TEXT = 30_000       # characters of a document handed back
MAX_GROUPS = 100
FILE_ID = re.compile(r"^[A-Za-z0-9_-]{10,200}$")


def _user() -> str:
    email = google_login.CURRENT_USER.get()
    if not email:
        raise ToolInputError("Is user ne Google se login nahi kiya, isliye unki Drive nahi dikhti.")
    return email


def _get(url: str, params: dict | None = None, raw: bool = False):
    try:
        token = google_login.access_token(_user())
    except google_login.GoogleError as e:
        raise ToolInputError(str(e))
    r = requests.get(url, params=params, headers={"authorization": f"Bearer {token}"}, timeout=TIMEOUT)
    if r.status_code in (403, 404):
        raise ToolInputError("Ye file nahi mili, ya is user ke paas iska access nahi hai.")
    if r.status_code != 200:
        raise ToolInputError(f"Google Drive ne error diya ({r.status_code}). Thodi der baad dobara try karo.")
    return r if raw else r.json()


def _quote(text: str) -> str:
    return text.replace("\\", "\\\\").replace("'", "\\'")


def _file_id(value: str) -> str:
    """Accepts an id or a full Drive/Sheets link."""
    value = str(value or "").strip()
    m = re.search(r"/d/([A-Za-z0-9_-]{10,})|[?&]id=([A-Za-z0-9_-]{10,})|/folders/([A-Za-z0-9_-]{10,})", value)
    if m:
        value = next(g for g in m.groups() if g)
    if not FILE_ID.match(value):
        raise ToolInputError("file_id sahi nahi hai. mydrive_search se file dhoondh ke uski id do.")
    return value


def _public(f: dict) -> dict:
    kind = next((k for k, v in KINDS.items() if v == f.get("mimeType")), "other")
    return {"id": f["id"], "name": f.get("name", ""), "type": kind, "modified": f.get("modifiedTime", "")[:10],
            "owner": ((f.get("owners") or [{}])[0]).get("displayName", ""), "link": f.get("webViewLink", "")}


# ---- search --------------------------------------------------------------------

def mydrive_search(args: dict) -> dict:
    query = " ".join(str(args.get("query", "")).split())[:100]
    if not query:
        raise ToolInputError("query khaali hai")
    kind = str(args.get("type", "any")).lower()
    words = [w for w in re.split(r"[\s_\-.,]+", query) if w][:6]
    by_name = " and ".join(f"name contains '{_quote(w)}'" for w in words)
    q = f"trashed = false and (({by_name}) or fullText contains '{_quote(query)}')"
    if kind in KINDS:
        q += f" and mimeType = '{KINDS[kind]}'"
    data = _get(f"{DRIVE}/files", {
        "q": q, "pageSize": 15, "corpora": "allDrives", "includeItemsFromAllDrives": "true", "supportsAllDrives": "true",
        "fields": "files(id,name,mimeType,modifiedTime,webViewLink,owners(displayName))"})
    files = [_public(f) for f in data.get("files", [])]
    return {"files": files, "count": len(files),
            "note": "" if files else "Is naam se kuch nahi mila. Naam ka chhota hissa ya doosra shabd try karo."}


# ---- read ----------------------------------------------------------------------

def _meta(file_id: str) -> dict:
    return _get(f"{DRIVE}/files/{file_id}", {"fields": "id,name,mimeType,modifiedTime,webViewLink,owners(displayName)",
                                              "supportsAllDrives": "true"})


def _sheet_values(file_id: str, tab: str) -> tuple[str, list[str], list[list[str]]]:
    info = _get(f"{SHEETS}/{file_id}", {"fields": "sheets.properties.title"})
    tabs = [s["properties"]["title"] for s in info.get("sheets", [])]
    if not tabs:
        raise ToolInputError("Is sheet mein koi tab nahi hai.")
    chosen = next((t for t in tabs if t.lower() == tab.lower()), None) if tab else tabs[0]
    if not chosen:
        raise ToolInputError(f"Tab '{tab}' nahi mila. Tabs: {', '.join(tabs)}")
    name = chosen.replace("'", "''")
    data = _get(f"{SHEETS}/{file_id}/values/'{name}'", {"valueRenderOption": "FORMATTED_VALUE"})
    values = [[str(c).strip() for c in row] for row in data.get("values", [])]
    return chosen, tabs, values


def _split_header(values: list[list[str]], header_row: int) -> tuple[list[str], list[list[str]]]:
    if header_row > 0:
        i = header_row - 1
    else:  # first row with at least two filled cells
        i = next((n for n, r in enumerate(values) if sum(1 for c in r if c) >= 2), 0)
    if i >= len(values):
        return [], []
    head = values[i]
    width = max([len(head), *(len(r) for r in values[i + 1:])] or [0])
    cols = [(head[c] if c < len(head) and head[c] else f"Column {c + 1}") for c in range(width)]
    rows = [r + [""] * (width - len(r)) for r in values[i + 1:] if any(r)]
    return cols, rows


def mydrive_read(args: dict) -> dict:
    file_id = _file_id(args.get("file_id", ""))
    meta = _meta(file_id)
    mime = meta.get("mimeType")
    out = {"file": _public(meta)}
    if mime == GSHEET:
        tab, tabs, values = _sheet_values(file_id, str(args.get("tab", "")).strip())
        cols, rows = _split_header(values, int(args.get("header_row") or 0))
        text = str(args.get("filter", "")).strip().lower()
        if text:
            rows = [r for r in rows if any(text in c.lower() for c in r)]
        limit = max(1, min(int(args.get("max_rows") or MAX_ROWS), MAX_ROWS))
        out.update(tab=tab, tabs=tabs, columns=cols, row_count=len(rows), rows=rows[:limit],
                   note=(f"Sirf pehli {limit} rows ({len(rows)} mein se). Total/ginti ke liye mydrive_sheet_total chalao."
                         if len(rows) > limit else ""))
        return out
    if mime == GDOC:
        text = _get(f"{DRIVE}/files/{file_id}/export", {"mimeType": "text/plain"}, raw=True).text
    elif mime == PDF:
        from pypdf import PdfReader
        content = _get(f"{DRIVE}/files/{file_id}", {"alt": "media", "supportsAllDrives": "true"}, raw=True).content
        text = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(content)).pages[:60])
    elif str(mime).startswith("text/"):
        text = _get(f"{DRIVE}/files/{file_id}", {"alt": "media", "supportsAllDrives": "true"}, raw=True).text
    else:
        raise ToolInputError("Sirf Google Sheets, Google Docs, PDF aur text files padh sakta hoon.")
    out.update(text=text[:MAX_TEXT], truncated=len(text) > MAX_TEXT)
    return out


# ---- totals ----------------------------------------------------------------------

def _number(cell: str) -> Decimal | None:
    s = cell.strip().replace(",", "").replace("₹", "").replace("Rs.", "").replace("Rs", "").replace(" ", "")
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    if not s or not re.fullmatch(r"-?\d+(\.\d+)?", s):
        return None
    try:
        n = Decimal(s)
    except InvalidOperation:
        return None
    return -n if neg else n


def _col(cols: list[str], name: str) -> int:
    want = " ".join(str(name).split()).lower()
    for i, c in enumerate(cols):
        if " ".join(c.split()).lower() == want:
            return i
    raise ToolInputError(f"Column '{name}' nahi mila. Columns: {', '.join(cols)}")


def mydrive_sheet_total(args: dict) -> dict:
    file_id = _file_id(args.get("file_id", ""))
    tab, _, values = _sheet_values(file_id, str(args.get("tab", "")).strip())
    cols, rows = _split_header(values, int(args.get("header_row") or 0))
    sum_names = args.get("sum_columns") or []
    if isinstance(sum_names, str):
        sum_names = [sum_names]
    sums = [_col(cols, n) for n in sum_names][:5]
    group = _col(cols, args["group_by"]) if args.get("group_by") else None
    if args.get("filter_column"):
        fc, fv = _col(cols, args["filter_column"]), str(args.get("filter_value", "")).strip().lower()
        rows = [r for r in rows if fv in r[fc].lower()]

    groups: dict[str, dict] = {}
    skipped = 0
    for r in rows:
        key = (r[group] or "(blank)") if group is not None else "Total"
        g = groups.setdefault(key, {"group": key, "rows": 0, **{cols[i]: Decimal(0) for i in sums}})
        g["rows"] += 1
        for i in sums:
            n = _number(r[i])
            if n is None:
                skipped += bool(r[i])
            else:
                g[cols[i]] += n
    order = cols[sums[0]] if sums else "rows"
    result = sorted(groups.values(), key=lambda g: g[order], reverse=True)
    for g in result:
        for i in sums:
            g[cols[i]] = float(round(g[cols[i]], 2))
    grand = {"rows": sum(g["rows"] for g in result), **{cols[i]: round(sum(g[cols[i]] for g in result), 2) for i in sums}}
    return {"tab": tab, "group_by": cols[group] if group is not None else None, "groups": result[:MAX_GROUPS],
            "group_count": len(result), "grand_total": grand,
            "note": f"{skipped} cells number nahi the, unhe chhoda." if skipped else ""}
