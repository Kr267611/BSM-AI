"""The signed-in person's own Google Drive, read-only, for the agent.

Every call uses that person's Google access (google_login.access_token), so
the agent sees exactly what they can see in Drive, nothing more. Totals are
computed here in Python, never by the model.
"""

import io
import re
from contextvars import ContextVar
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher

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

# Evals put a pretend Drive here (a callable that answers like the Drive API). It is per run
# (a context variable), so a live user's Drive is never mixed with test files.
FAKE: ContextVar = ContextVar("bsm_fake_drive", default=None)


def _user() -> str:
    email = google_login.CURRENT_USER.get()
    if not email:
        raise ToolInputError("This user did not sign in with Google, so their Drive is not available.")
    return email


def _get(url: str, params: dict | None = None, raw: bool = False):
    fake = FAKE.get()
    if fake is not None:
        return fake(url, params or {}, raw)
    try:
        token = google_login.access_token(_user())
    except google_login.GoogleError as e:
        raise ToolInputError(str(e)) from e
    r = requests.get(url, params=params, headers={"authorization": f"Bearer {token}"}, timeout=TIMEOUT)
    if r.status_code in (403, 404):
        raise ToolInputError("File not found, or this user has no access to it.")
    if r.status_code != 200:
        raise ToolInputError(f"Google Drive returned an error ({r.status_code}). Please try again shortly.")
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
        raise ToolInputError("file_id is not valid. Find the file with mydrive_search and pass its id.")
    return value


def _public(f: dict) -> dict:
    kind = next((k for k, v in KINDS.items() if v == f.get("mimeType")), "other")
    return {"id": f["id"], "name": f.get("name", ""), "type": kind, "modified": f.get("modifiedTime", "")[:10],
            "owner": ((f.get("owners") or [{}])[0]).get("displayName", ""), "link": f.get("webViewLink", "")}


# ---- search --------------------------------------------------------------------

# Words that say what to do or what kind of thing it is, not which file: they never decide a match.
STOPWORDS = {
    "a", "an", "the", "to", "of", "and", "in", "on", "for", "from", "with", "my", "me", "our", "please", "pls",
    "find", "search", "show", "open", "get", "give", "read", "check", "look", "where", "is", "which", "what",
    "sheet", "sheets", "file", "files", "doc", "docs", "document", "spreadsheet", "excel", "google", "drive", "pdf",
    "ka", "ki", "ke", "ko", "se", "me", "mein", "mai", "aur", "wala", "wali", "wale", "hai", "kaha", "kahan",
    "dhoondh", "dhoondho", "dhundh", "dhundho", "dhundo", "dhoondo", "dikhao", "dikha", "batao", "bata", "kholo",
}
FIELDS = "files(id,name,mimeType,modifiedTime,webViewLink,owners(displayName))"
MATCH_AT = 0.75  # how alike a query word and a name word must be to count as the same word


def _tokens(text: str) -> list[str]:
    # split "OldGrey_v2" style names too: on non-letters/digits and on lower->Upper changes
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)
    return [t for t in re.split(r"[^0-9A-Za-zऀ-ॿ]+", text.lower()) if t]


def _query_words(query: str) -> list[str]:
    words = list(dict.fromkeys(_tokens(query)))  # unique, in order
    keep = [w for w in words if w not in STOPWORDS and len(w) > 1]
    return (keep or words)[:8]


def _alike(word: str, token: str) -> float:
    if word == token:
        return 1.0
    short, long_ = sorted((word, token), key=len)
    if len(short) >= 3 and long_.startswith(short):
        return 0.9  # "prog" ~ "program", "v1" handled by equality
    if len(short) >= 4 and len(long_) >= 4:
        return SequenceMatcher(None, word, token).ratio()  # typos: "prograzm" ~ "program"
    return 0.0


def _score(words: list[str], name: str) -> float:
    """0..1: how much of the query this file name covers."""
    toks = _tokens(name)
    if not toks or not words:
        return 0.0
    total = 0.0
    for w in words:
        best = max(_alike(w, t) for t in toks)
        if best >= MATCH_AT:
            total += best
    return total / len(words)


def _list(q: str, size: int, order: bool) -> list[dict]:
    params = {"q": q, "pageSize": size, "corpora": "allDrives", "includeItemsFromAllDrives": "true",
              "supportsAllDrives": "true", "fields": FIELDS}
    if order:
        params["orderBy"] = "modifiedTime desc"
    return _get(f"{DRIVE}/files", params).get("files", [])


def mydrive_search(args: dict) -> dict:
    query = " ".join(str(args.get("query", "")).split())[:120]
    if not query:
        raise ToolInputError("query is empty")
    kind = str(args.get("type", "any")).lower()
    words = _query_words(query)
    base = "trashed = false" + (f" and mimeType = '{KINDS[kind]}'" if kind in KINDS else "")

    # Drive's "name contains" matches the start of a word in the name, so also ask for the first
    # letters of long words: a typo near the end ("prograzm") still finds "Program".
    stems = list(dict.fromkeys([*words, *(w[:5] for w in words if len(w) >= 7)]))
    by_name = " or ".join(f"name contains '{_quote(s)}'" for s in stems)
    found: dict[str, tuple[float, dict]] = {}
    for f in _list(f"{base} and ({by_name})", 100, order=True):
        found[f["id"]] = (_score(words, f.get("name", "")), f)
    # Files whose text (not name) has all the words: weaker, but finds a sheet by what is inside it.
    by_text = " and ".join(f"fullText contains '{_quote(w)}'" for w in words)
    for f in _list(f"{base} and {by_text}", 20, order=False):
        s = max(_score(words, f.get("name", "")), 0.35)
        if f["id"] not in found or found[f["id"]][0] < s:
            found[f["id"]] = (s, f)

    ranked = sorted((v for v in found.values() if v[0] > 0),
                    key=lambda v: (v[0], v[1].get("modifiedTime", "")), reverse=True)[:10]
    files = [{**_public(f), "match": f"{round(s * 100)}%"} for s, f in ranked]
    if not files:
        note = (f"Kuch nahi mila (shabd: {', '.join(words)}). Naam ka sirf ek khaas shabd leke dobara "
                "mydrive_search chalao; phir bhi na mile to user ko batao kaunse shabd try kiye aur poochho "
                "file ka naam kya hai.")
    elif ranked[0][0] < 0.99:
        note = ("Poora naam kisi file se match nahi hua; ye sabse milte-julte hain (match % dekho). "
                "Sabse upar wali sahi lage to use kholo, warna user ko ye naam dikha ke poochho.")
    else:
        note = ""
    return {"searched_words": words, "files": files, "count": len(files), "note": note}


# ---- every sheet (the + button's list) ------------------------------------------

LIST_LIMIT = 3000


def list_sheets(limit: int = LIST_LIMIT) -> list[dict]:
    """Every Google Sheet this person can open (own, shared with them, shared drives), newest first."""
    out, token = [], None
    while len(out) < limit:
        params = {"q": f"trashed = false and mimeType = '{GSHEET}'", "pageSize": 1000, "corpora": "allDrives",
                  "includeItemsFromAllDrives": "true", "supportsAllDrives": "true", "orderBy": "modifiedTime desc",
                  "fields": "nextPageToken," + FIELDS}
        if token:
            params["pageToken"] = token
        res = _get(f"{DRIVE}/files", params)
        out += res.get("files", [])
        token = res.get("nextPageToken")
        if not token:
            break
    return [{"id": f["id"], "name": f.get("name", ""), "modified": f.get("modifiedTime", ""),
             "owner": ((f.get("owners") or [{}])[0]).get("displayName", "")} for f in out[:limit]]


def sheet_info(file_id: str, max_tabs: int = 20) -> dict:
    """A sheet's tabs, their size and their first row (the headings), in two Sheets API calls."""
    file_id = _file_id(file_id)
    meta = _get(f"{SHEETS}/{file_id}", {"fields": "properties.title,sheets.properties(title,gridProperties.rowCount)"})
    tabs = [{"tab": t["properties"]["title"], "rows": t["properties"].get("gridProperties", {}).get("rowCount", 0)}
            for t in meta.get("sheets", [])][:max_tabs]
    if tabs:
        ranges = ["'" + t["tab"].replace("'", "''") + "'!1:1" for t in tabs]
        heads = _get(f"{SHEETS}/{file_id}/values:batchGet", {"ranges": ranges, "valueRenderOption": "FORMATTED_VALUE"})
        for t, vr in zip(tabs, heads.get("valueRanges", [])):
            t["header"] = [str(c).strip() for c in ((vr.get("values") or [[]])[0])]
    for t in tabs:
        t.setdefault("header", [])
    return {"title": meta.get("properties", {}).get("title", ""), "tabs": tabs}


def tab_names(file_id: str) -> list[str]:
    """Every tab that has cells (a chart on its own tab has none)."""
    info = _get(f"{SHEETS}/{_file_id(file_id)}", {"fields": "sheets.properties(title,sheetType,gridProperties.rowCount)"})
    tabs = [s["properties"] for s in info.get("sheets", [])]
    return [t["title"] for t in tabs if t.get("sheetType", "GRID") == "GRID"]


def _render(raw: bool) -> dict:
    """raw: what a cell holds (a date is Google's day number), not how the sheet shows it, which differs per sheet."""
    return {"valueRenderOption": "UNFORMATTED_VALUE", "dateTimeRenderOption": "SERIAL_NUMBER"} if raw \
        else {"valueRenderOption": "FORMATTED_VALUE"}


def _grid(rows: list[list], raw: bool) -> list[list]:
    return [[c if raw and not isinstance(c, str) else str(c).strip() for c in row] for row in rows]


def ranges(file_id: str, wanted: list[str], raw: bool = False) -> list[list[list]]:
    """Several ranges ("'Tab'!A1:ZZ40") in one call, as the sheet shows them (or raw); one grid per range."""
    data = _get(f"{SHEETS}/{_file_id(file_id)}/values:batchGet", {"ranges": wanted, **_render(raw)})
    return [_grid(vr.get("values", []), raw) for vr in data.get("valueRanges", [])]


def formulas(file_id: str, wanted: list[str]) -> list[list[list]]:
    """The same ranges with the formulas that stand in the cells."""
    data = _get(f"{SHEETS}/{_file_id(file_id)}/values:batchGet", {"ranges": wanted, "valueRenderOption": "FORMULA"})
    return [vr.get("values", []) for vr in data.get("valueRanges", [])]


# ---- read ----------------------------------------------------------------------

def _meta(file_id: str) -> dict:
    return _get(f"{DRIVE}/files/{file_id}", {"fields": "id,name,mimeType,modifiedTime,webViewLink,owners(displayName)",
                                              "supportsAllDrives": "true"})


def _sheet_values(file_id: str, tab: str, raw: bool = False) -> tuple[str, list[str], list[list]]:
    info = _get(f"{SHEETS}/{file_id}", {"fields": "sheets.properties.title"})
    tabs = [s["properties"]["title"] for s in info.get("sheets", [])]
    if not tabs:
        raise ToolInputError("This sheet has no tabs.")
    chosen = next((t for t in tabs if t.lower() == tab.lower()), None) if tab else tabs[0]
    if not chosen:
        raise ToolInputError(f"Tab '{tab}' not found. Tabs: {', '.join(tabs)}")
    name = chosen.replace("'", "''")
    data = _get(f"{SHEETS}/{file_id}/values/'{name}'", _render(raw))
    return chosen, tabs, _grid(data.get("values", []), raw)


def _sheet_cells(file_id: str, tab: str) -> list[list[dict]]:
    """A tab's cells with their links (hyperlinks, rich-text links, smart chips) and IMPORTRANGE formulas, for the FMS panel's
    system list."""
    from . import fms_master
    file_id = _file_id(file_id)
    info = _get(f"{SHEETS}/{file_id}", {"fields": "sheets.properties.title"})
    tabs = [s["properties"]["title"] for s in info.get("sheets", [])]
    chosen = next((t for t in tabs if t.lower() == tab.lower()), None) if tab else (tabs[0] if tabs else None)
    if not chosen:
        raise ToolInputError(f"Tab '{tab}' not found. Tabs: {', '.join(tabs)}")
    data = _get(f"{SHEETS}/{file_id}", {
        "ranges": "'" + chosen.replace("'", "''") + "'", "includeGridData": "true",
        "fields": "sheets(data(rowData(values(formattedValue,userEnteredValue(formulaValue),hyperlink,"
                  "textFormatRuns(startIndex,format(link(uri))),"
                  "chipRuns(chip(richLinkProperties(uri)))))))"})
    sheets = data.get("sheets") or [{}]
    return fms_master.cells_from_grid_data(((sheets[0].get("data") or [{}])[0]).get("rowData", []))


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
        raise ToolInputError("Only Google Sheets, Google Docs, PDF and text files can be read.")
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
    raise ToolInputError(f"Column '{name}' not found. Columns: {', '.join(cols)}")


def mydrive_sheet_total(args: dict) -> dict:
    file_id = _file_id(args.get("file_id", ""))
    tab, _, values = _sheet_values(file_id, str(args.get("tab", "")).strip())
    cols, rows = _split_header(values, int(args.get("header_row") or 0))
    return total(tab, cols, rows, args)


def total(tab: str, cols: list[str], rows: list[list[str]], args: dict) -> dict:
    """Exact sums (optionally per group, optionally filtered) over a sheet's rows; shared by every sheet-total tool."""
    rows = [r + [""] * (len(cols) - len(r)) for r in rows]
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
