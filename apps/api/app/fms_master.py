"""FMS panel: the company's own system list (a sheet like "System Creation FMS", tab "System Details"), read as is.
Pure: no database, no Google. Input is a grid of cells, each {"text": str, "links": [url, ...]}, because the
links to a system's sheet, Looker or AppSheet sit inside the cells as hyperlinks, not as text. A cell that takes its value
from another sheet also has its "formula".

The header row is found by its labels (System Name, Department, Current Status, Format, PC, PS/HOD, Owner); rows
above it (the sheet's own counts) are ignored. Every link in a system's row is kept, in column order.

A system's sheet is the one its score in the list is taken from (IMPORTRANGE of a "Data Feeder" cell): the link beside it is
often still the old, closed file, or names two files. Without such a score it is the first linked sheet.
"""

import re
from collections import Counter

from . import fms_feeder

NO_DEPARTMENT = "No department"
SHEET_FORMATS = ("fms", "checklist")  # these live in a Google Sheet BSM AI can score; others stay links

_SHEET_ID = re.compile(r"/spreadsheets/d/([A-Za-z0-9_-]{6,})")
_URL = re.compile(r"https?://[^\s,;]+")
_TAKEN = re.compile(r"""importrange\(\s*"([^"]+)"\s*[,;]\s*"([^"]+)!""", re.I)  # IMPORTRANGE("<link or id>", "<tab>!H4")
SHEET_URL = "https://docs.google.com/spreadsheets/d/{}/edit"
STATUS_GROUPS = ("roll_out", "alignment", "hold", "closed", "none")


def _text(v) -> str:
    return " ".join(str(v if v is not None else "").split())


def _key(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9+]+", " ", text.lower()).split())


def _column(label: str) -> str | None:
    t = _key(label)
    if t in ("system name", "system", "name of system", "system names"):
        return "name"
    if t.startswith("department") or t in ("dept", "dept name"):
        return "department"
    if "status" in t:
        return "status"
    if t.startswith("format") or t == "type":
        return "format"
    if t == "pc" or t.startswith("pc "):
        return "pc"
    if t in ("ps", "hod", "ps hod", "hod ps") or "hod" in t.split():
        return "hod"
    if "owner" in t or t == "mdo":
        return "owner"
    return None


def sheet_id(url: str) -> str:
    """The Google Sheet a link points to; "" for any other link."""
    m = _SHEET_ID.search(url)
    return m[1] if m else ""


def link_kind(url: str) -> str:
    u = url.lower()
    if "/spreadsheets/" in u:
        return "Sheet"
    if "lookerstudio." in u or "datastudio." in u:
        return "Looker"
    if "appsheet" in u:
        return "AppSheet"
    if "/forms/" in u or "forms.gle" in u:
        return "Form"
    if "sites.google." in u:
        return "Site"
    return "Link"


def status_text(raw: str) -> str:
    """The sheet's status, with every spelling of Roll out made one (only that status is scored)."""
    s = _text(raw)
    return "Roll out" if _key(s).replace(" ", "") == "rollout" else s


def status_group(status: str) -> str:
    t = _key(status)
    if not t:
        return "none"
    if t.replace(" ", "") == "rollout" or t in ("running", "live"):
        return "roll_out"
    if t.startswith(("align", "creat", "plan")):
        return "alignment"
    if t.startswith("hold"):
        return "hold"
    if t.startswith(("clos", "archiv")):
        return "closed"
    return "none"


def is_sheet_format(fmt: str) -> bool:
    f = (fmt or "").lower()
    return any(k in f for k in SHEET_FORMATS)


def _header(grid: list[list[dict]]) -> tuple[int, dict[str, int]]:
    for r, row in enumerate(grid[:30]):
        cols: dict[str, int] = {}
        for c, cell in enumerate(row):
            kind = _column(_text(cell.get("text")))
            if kind and kind not in cols:
                cols[kind] = c
        if "name" in cols and "department" in cols:
            return r, cols
    raise ValueError("The system list has no heading row with 'System Name' and 'Department'")


def scored_sheet(row: list[dict]) -> str:
    """The sheet whose score tab this row's score comes from (most of its score cells, when they do not agree); "" for none."""
    found = Counter(sheet_id(where) or where for cell in row for where, tab in _TAKEN.findall(cell.get("formula") or "")
                    if fms_feeder.is_score_name(tab.strip().strip("'")))
    return found.most_common(1)[0][0] if found else ""


def read(grid: list[list[dict]]) -> dict:
    h, cols = _header(grid)
    systems, skipped, seen = [], [], {}
    for r in range(h + 1, len(grid)):
        row = grid[r]

        def get(kind: str) -> str:
            c = cols.get(kind)
            return _text(row[c].get("text")) if c is not None and c < len(row) else ""

        name = get("name")
        if not name:
            continue
        dept = get("department") or NO_DEPARTMENT
        key = (dept.lower(), name.lower())
        if key in seen:
            skipped.append({"row": r + 1, "name": name, "reason": f"Already listed above in row {seen[key]}"})
            continue
        seen[key] = r + 1
        urls: list[str] = []
        for cell in row:
            for u in [*cell.get("links", []), *_URL.findall(_text(cell.get("text")))]:
                u = u.strip()
                if u and u not in urls:
                    urls.append(u)
        fmt = get("format")
        sheet, scored = "", ""
        if is_sheet_format(fmt):
            scored = scored_sheet(row)
            if scored:  # the sheet in use comes first, for the panel too
                mine = [u for u in urls if sheet_id(u) == scored] or [SHEET_URL.format(scored)]
                urls = mine + [u for u in urls if u not in mine]
            sheet = next((i for u in urls if (i := sheet_id(u))), "")
        links = [{"kind": link_kind(u), "url": u} for u in urls]
        systems.append({"row": r + 1, "name": name, "department": dept, "status": status_text(get("status")),
                        "format": fmt, "pc": get("pc"), "hod": get("hod"), "owner": get("owner"),
                        "links": links, "spreadsheet_id": sheet, "scored": bool(scored)})
    return {"header_row": h + 1, "systems": systems, "skipped": skipped}


def summary(systems: list[dict]) -> list[dict]:
    """Per department, in list order (blank department last): total and how many in each status group."""
    out: dict[str, dict] = {}
    for s in systems:
        d = out.setdefault(s["department"], {"department": s["department"], "total": 0,
                                             **{g: 0 for g in STATUS_GROUPS}})
        d["total"] += 1
        d[status_group(s["status"])] += 1
    rows = [v for k, v in out.items() if k != NO_DEPARTMENT]
    return rows + ([out[NO_DEPARTMENT]] if NO_DEPARTMENT in out else [])


def cells_from_grid_data(row_data: list[dict]) -> list[list[dict]]:
    """Google Sheets API rowData (spreadsheets.get with includeGridData) -> cells with their links and IMPORTRANGE formulas."""
    out = []
    for row in row_data:
        cells = []
        for v in row.get("values", []) or []:
            links = []
            for u in [v.get("hyperlink"),
                      *((run.get("format") or {}).get("link", {}).get("uri") for run in v.get("textFormatRuns") or []),
                      *(((run.get("chip") or {}).get("richLinkProperties") or {}).get("uri")
                        for run in v.get("chipRuns") or [])]:
                if u and u not in links:
                    links.append(u)
            formula = (v.get("userEnteredValue") or {}).get("formulaValue") or ""
            cells.append({"text": _text(v.get("formattedValue")), "links": links,
                          **({"formula": formula} if "importrange" in formula.lower() else {})})
        out.append(cells)
    return out
