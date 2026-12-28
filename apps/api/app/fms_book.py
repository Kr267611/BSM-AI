"""What stands in every tab of a Google Sheet: what the tab is for, what each column holds, and the logic in its formulas, told with
the headings instead of the cell addresses. Pure: grids in, plain lists out. Rows are not kept, only what describes them
(docs/superpowers/specs/2026-12-28-fms-sheet-book-design.md).
"""

import re
from collections import Counter

from . import fms_feeder, fms_layout, fms_method, fms_tabs

VERSION = 1       # raise it when a tab is understood better: every sheet is then read once more
MAX_COLS = 300
MAX_FORMULA = 400  # letters of one formula
MAX_NAMED = 4     # columns and tabs named in "Worked out from ..."
FEW = 12          # a column with more different words is no list of fixed words
SHOWN = 6         # of those words
MAX_WORD = 40
MAX_LINES = 30    # lines of a tab of plain text
LONG = 25         # letters of a stage's name that a formula repeats in full
SURE = 0.8        # share of a column's cells that says what it holds
# What formulas and checkboxes filled down to the last row leave in rows nobody has used yet.
UNUSED = {"", "false", "0", "0.0", "0.00", "-", "–", "#n/a", "#ref!", "#value!", "#name?", "#div/0!", "#error!"}
ERROR = re.compile(r"^#(n/a|ref!|value!|name\?|div/0!|error!|num!|null!)$", re.I)
EMAIL = re.compile(r"^\S+@\S+\.\S+$")
LINK = re.compile(r"^https?://", re.I)
FORM = re.compile(r"^form[ _]?responses?\b", re.I)
HOLIDAYS = re.compile(r"\bholidays?\b", re.I)
PERSON = re.compile(r"\b(name|doer|employee|staff|person)\b", re.I)
DOER = re.compile(r"\bdoers?\b", re.I)
STAGE_NO = re.compile(r"^(stage|step|st|s)[\s.\-]*\d+\b", re.I)
CONTACT = re.compile(r"\b(e-?mail|phone|mobile|contact|whatsapp|emp(loyee)?[ .]*(id|code|no))\b", re.I)


def text(v) -> str:
    return " ".join(str("" if v is None else v).split())


# ---- headings ------------------------------------------------------------------------------------------

def _is_word(cell: str) -> bool:
    return bool(cell) and _number(cell) is None and fms_layout.parse_date(cell) is None


def _number(cell: str) -> float | None:
    s = re.sub(r"[₹,\s%()]|^rs\.?", "", cell.lower())
    return float(s) if re.fullmatch(r"-?\d+(\.\d+)?", s) else None


def table_header(grid: list[list]) -> int:
    """The sheet row of a tab's headings: the stage headings, else the first well-filled row of words near the top.
    0 when the tab is not a table (notes, instructions)."""
    try:
        return fms_layout.detect(grid)["header_row"]
    except ValueError:
        pass
    top = [[text(c) for c in r] for r in grid[:fms_layout.TOP_ROWS]]
    widest = max((sum(1 for c in r if c) for r in top), default=0)
    for i, r in enumerate(top[:15]):
        filled = sum(1 for c in r if c)
        if filled >= max(2, 0.6 * widest) and sum(1 for c in r if _is_word(c)) > filled / 2:
            return i + 1
    return 0


def column_names(grid: list[list], header: int) -> list[str]:
    """One name per column, never the same twice: the heading; a repeated one ("Plan") with its stage or column letter."""
    head = [text(c) for c in grid[header - 1]] if 0 < header <= len(grid) else []
    width = max([len(head), *(len(r) for r in grid[header:])])
    head += [""] * (width - len(head))
    try:
        layout = fms_layout.detect(grid)
        stages = layout["stages"] if layout["header_row"] == header else []
    except ValueError:
        stages = []
    out: list[str] = []
    for c, h in enumerate(head):
        name = h or f"Column {fms_layout.column(c)}"
        if h and head.count(h) > 1:
            stage = next((s["name"] for s in reversed(stages) if s["plan_col"] <= c), "")
            name = f"{stage}: {h}" if stage else f"{h} ({fms_layout.column(c)})"
        out.append(name if name not in out else f"{name} ({fms_layout.column(c)})")
    return out


def heading(grid: list[list], header: int = 0) -> tuple[int, list[str]]:
    """(row of the headings, one name per column) of a tab, from its first rows with dates as numbers. `header`: the row, when known."""
    header = header or table_header(grid)
    grid = [[_seen(v) for v in r] if i == header else r for i, r in enumerate(grid, 1)]
    return header, column_names(grid, header)[:MAX_COLS]


def _seen(v):
    """A cell above the rows as the sheet shows it: 46357 is a week or month written as a date."""
    if isinstance(v, (int, float)) and not isinstance(v, bool) and 40000 <= v <= 60000 and (d := fms_layout.parse_date(v)):
        return f"{d.day} {d:%b %Y}"
    return v


def brief(names: list[str]) -> list[str]:
    """The names as a formula shows them: "STAGE 2: Plan" for a stage whose name is a whole sentence."""
    out = []
    for n in names:
        stage, _, h = n.rpartition(": ")
        if len(stage) > LONG:
            n = f"{m[0] if (m := STAGE_NO.match(stage)) else stage[:LONG].rstrip() + '…'}: {h}"
        out.append(n)
    return [b if out.count(b) == 1 else n for b, n in zip(out, names)]


def used_rows(grid: list[list], header: int, names: list[str]) -> list[tuple[int, list]]:
    """The rows below the headings that hold something: (sheet row, cells). A serial number alone does not fill a row."""
    serial = {c for c, n in enumerate(names) if re.sub(r"[^a-z]", "", n.lower()) in fms_tabs.SERIAL}
    return [(i, r) for i, r in enumerate(grid[header:], header + 1) if any(text(v).casefold() not in UNUSED for c, v in enumerate(r) if c not in serial)]


# ---- what a tab and its columns hold ---------------------------------------------------------------------

def _kind(v, t: str) -> str:
    if isinstance(v, bool) or t.casefold() in ("true", "false"):
        return "yes or no"
    if ERROR.match(t):
        return "error"
    if isinstance(v, (int, float)) or _number(t) is not None:
        return "dates" if fms_layout.parse_date(v) else "numbers"
    return "dates" if fms_layout.parse_date(v) else "emails" if EMAIL.match(t) else "links" if LINK.match(t) else "words"


def _column(c: int, name: str, rows: list[tuple[int, list]]) -> dict:
    kinds, words = Counter(), Counter()
    for _, r in rows:
        v = r[c] if c < len(r) else ""
        if t := text(v):
            kinds[k := _kind(v, t)] += 1
            if k == "words":
                words[t[:MAX_WORD]] += 1
    errors = kinds.pop("error", 0)
    filled = kinds.total()
    kind, n = kinds.most_common(1)[0] if kinds else ("", 0)
    if kind == "dates" and not re.search(r"date|plan|actual|time|day|when|\bon\b", name, re.I) and _spread(rows, c):
        kind = "numbers"  # 45,000 metres look like a date's number too
    out = {"col": fms_layout.column(c), "name": name, "holds": kind if n >= SURE * filled else "mixed", "filled": filled}
    if errors:
        out["errors"] = errors
    if out["holds"] == "words" and len(words) <= FEW and filled >= 2 * len(words):
        out["values"] = [f"{w} ({n})" for w, n in words.most_common(SHOWN)]
    return out


def _spread(rows: list[tuple[int, list]], c: int) -> bool:
    """Whether numbers without a date's heading are plain numbers: some of them are no day of these years."""
    cells = [r[c] for _, r in rows if c < len(r) and isinstance(r[c], (int, float)) and not isinstance(r[c], bool)]
    return any(not 40000 <= v <= 60000 for v in cells)


def page(tab: str, values: list[list], head: tuple[int, list[str]], layout: dict | None) -> dict:
    """A tab from all its rows, still without its formulas. `head`: heading(). `layout`: the saved one, when the tab counts for the score."""
    header, names = head
    width = min(MAX_COLS, max((len(r) for r in values), default=0))
    names = names + [f"Column {fms_layout.column(c)}" for c in range(len(names), width)]
    rows = used_rows(values, header, names)
    out = {"tab": tab, "is": _is(tab, values, header, names, layout), "rows": len(rows), "header_row": header, "last_row": rows[-1][0] if rows else header, "columns": []}
    if not header and (lines := fms_method.notes(values)[:MAX_LINES]):
        return {**out, "lines": lines}
    for c, name in enumerate(names):
        one = _column(c, name, rows)
        if one["filled"] or one.get("errors") or not name.startswith("Column "):
            out["columns"].append(one)
    return out


def unread(tab: str) -> dict:
    """A tab that Google did not give."""
    return {"tab": tab, "is": "Could not be read", "rows": 0, "header_row": 0, "last_row": 0, "columns": []}


def _is(tab: str, values: list[list], header: int, names: list[str], layout: dict | None) -> str:
    if layout:
        n = len(layout["stages"])
        return "Checklist" if fms_method.is_checklist(layout) else f"FMS, {n} {'stage' if n == 1 else 'stages'}"
    if fms_feeder.is_score(tab, values[:fms_layout.TOP_ROWS]):
        return "The company's own score"
    if fms_tabs.by_name(tab):
        return "A copy or an old tab, by its name"
    if fms_method.NOTES.match(tab):
        return "Rules" if fms_method.RULES_TAB.match(tab) else "How to use"
    if not any(text(v) for r in values for v in r):
        return "Empty"
    if HOLIDAYS.search(tab):
        return "Holidays"
    if not header:
        return "Notes"
    if FORM.match(tab) or names[0].casefold() == "timestamp":
        return "Answers of a form"
    try:
        if fms_layout.detect(values[:fms_layout.TOP_ROWS], title=tab)["stages"]:
            return "Has stages, but does not count for the score"
    except ValueError:
        pass
    if any(PERSON.search(n) for n in names) and any(CONTACT.search(n) for n in names):
        return "A list of people"
    return "A list with doers" if any(DOER.search(n) for n in names) else "A list"


# ---- the logic of the formulas -------------------------------------------------------------------------------

_STRING = re.compile(r'("(?:[^"]|"")*")')
_REF = re.compile(r"(?<![\w.#'!])(?:(?:'((?:[^']|'')+)'|([^\W\d][\w.]*))!)?\$?([A-Z]{1,3})(?:\$?(\d+))?(?::\$?([A-Z]{1,3})(?:\$?(\d+))?)?(?![\w.(!])")
_FUNCTION = re.compile(r"([A-Z][A-Z0-9.]*)\(")
_SHEET_ID = re.compile(r"[\w-]{25,}")
_WIDE = re.compile(r"^=\s*(?:IFERROR\(|ARRAYFORMULA\(|SORT\()*\s*(QUERY|FILTER|IMPORTRANGE|UNIQUE|TRANSPOSE|SORTN?|\{)", re.I)  # fills the columns beside it too
ROWS = {"QUERY", "FILTER", "UNIQUE", "SORT", "SORTN", "TRANSPOSE"}
LOOKUP = {"VLOOKUP", "XLOOKUP", "HLOOKUP", "LOOKUP", "MATCH", "INDEX"}
COUNT = {"COUNTIF", "COUNTIFS", "COUNTA", "COUNT", "COUNTUNIQUE"}
ADD = {"SUMIF", "SUMIFS", "SUM", "SUMPRODUCT", "SUBTOTAL"}
AVERAGE = {"AVERAGE", "AVERAGEIF", "AVERAGEIFS"}
WORKDAYS = {"WORKDAY", "WORKDAY.INTL"}
TODAY = {"TODAY", "NOW"}


def _index(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def _name(names: list[str], c: int) -> str:
    return names[c] if c < len(names) else f"Column {fms_layout.column(c)}"


def told(formula: str, row: int, tab: str, heads: dict[str, tuple[int, list[str]]], top: list[list], holds: str = "") -> dict:
    """One formula in words. "formula": with headings instead of cells; "how": one line; "columns" / "tabs": what it uses; "sheets": ids of
    other Google Sheets; "elsewhere": it takes something from another Google Sheet. `top`: the tab's first rows."""
    header, names = heads.get(tab) or (0, [])
    names = brief(names)
    columns, tabs, sheets, their_tabs = {}, {}, {}, {}
    lower = {t.casefold(): t for t in heads}

    def ref(m: re.Match) -> str:
        other, a, r1, b = (m[1] or m[2] or "").replace("''", "'"), m[3], m[4], m[5]
        if not r1 and not b:
            return m[0]  # a letter that is no cell: a name inside LET or LAMBDA
        first, last = _index(a), _index(b) if b else _index(a)
        cells = m[0].rpartition("!")[2].replace("$", "")
        if other:
            other = lower.get(other.casefold(), other)
            tabs[other] = None
            at, theirs = heads.get(other) or (0, [])
            theirs = brief(theirs)
            if not at or r1 and int(r1) <= at and not b or first >= len(theirs):
                return f"[{other} › {cells}]"
            return f"[{other} › {_name(theirs, first)}{f' to {_name(theirs, last)}' if last != first else ''}]"
        if r1 and int(r1) <= header and not b:
            above = top[int(r1) - 1] if int(r1) <= len(top) else []
            value = text(_seen(above[first])) if first < len(above) else ""
            return f"[{cells}: {value}]" if value and int(r1) < header else f"[{cells}]"
        for c in range(first, min(last, first + MAX_NAMED) + 1):
            columns[_name(names, c)] = None
        said = _name(names, first) + (f" to {_name(names, last)}" if last != first else "")
        if not b and int(r1) != row:
            off = int(r1) - row
            said += f", {abs(off)} {'row' if abs(off) == 1 else 'rows'} {'up' if off < 0 else 'down'}" if abs(off) <= 3 else f", row {r1}"
        return f"[{said}]"
    parts = _STRING.split(formula.strip())
    code = " ".join(parts[::2])
    functions = set(_FUNCTION.findall(code.upper()))
    for i, p in enumerate(parts):
        if i % 2 == 0:
            parts[i] = re.sub(r"\s+", " ", _REF.sub(ref, p))
        elif "docs.google.com/spreadsheets" in p or parts[i - 1].upper().rstrip().endswith("IMPORTRANGE("):
            sheets.update(dict.fromkeys(_SHEET_ID.findall(p)))
            if len(parts) > i + 2 and (their := parts[i + 2].strip('"').rpartition("!")[0]):
                their_tabs[their.strip("'")] = None
            parts[i] = '"another Google Sheet"'
    said = "".join(parts)
    out = {"formula": said if len(said) <= MAX_FORMULA else said[:MAX_FORMULA].rstrip() + "…", "columns": list(columns), "tabs": [t for t in tabs if t != tab],
           "sheets": list(sheets), "elsewhere": "IMPORTRANGE" in functions}
    return {**out, "how": _how(functions, {**out, "their_tabs": list(their_tabs)}, holds)}


def _listed(columns: list[str], tabs: list[str]) -> str:
    """"Status, Actual and the tab Holidays"."""
    items = columns[:MAX_NAMED]
    more = len(columns) - len(items)
    items += [f"the tab {t}" for t in tabs[:MAX_NAMED]]
    more += len(tabs) - min(len(tabs), MAX_NAMED)
    items += [f"{more} more"] if more else []
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def _how(functions: set[str], used: dict, holds: str) -> str:
    """What a formula does, in one line."""
    columns, tabs = used["columns"], used["tabs"]
    if used["elsewhere"]:
        return f"Comes from {_listed([], used['their_tabs'])} of another Google Sheet" if used["their_tabs"] else "Comes from another Google Sheet"
    if not columns and not tabs:
        return "Today's date" if functions & TODAY else "Set by a formula"
    everything = _listed(columns, tabs)
    if functions & LOOKUP and tabs:
        said = f"Looked up in {_listed([], tabs)}" + (f" by {_listed(columns[:2], [])}" if columns else "")
    elif functions & ROWS:
        said = f"Rows taken from {_listed([], tabs) if tabs else everything}"
    elif functions & COUNT:
        said = f"Counted from {everything}"
    elif functions & AVERAGE:
        said = f"The average of {everything}"
    elif functions & ADD:
        said = f"Added up from {everything}"
    elif functions & WORKDAYS or holds == "dates":
        said = f"A date worked out from {everything}"
    else:
        said = f"Worked out from {everything}"
    return said + (", and changes every day" if functions & TODAY else "")


def _is_total(formula: str, c: int) -> bool:
    """A total row's cell: it adds up, counts or averages the column it stands in, and nothing else."""
    code = " ".join(_STRING.split(formula)[::2])
    refs = [m for m in _REF.finditer(code) if m[4] or m[5]]
    return (bool(refs) and all(not (m[1] or m[2]) and _index(m[3]) == c and (not m[5] or _index(m[5]) == c) for m in refs)
            and bool(set(_FUNCTION.findall(code.upper())) & (ADD | COUNT | AVERAGE)))


def explain(p: dict, rows: list[tuple[int, list]], heads: dict[str, tuple[int, list[str]]], top: list[list]) -> None:
    """Add to a page how each column is worked out. `rows`: (sheet row, its cells with their formulas) of some rows; the newest one with a
    formula says how a column works now, because old rows are often pasted as plain values."""
    heads = {**heads, p["tab"]: (p["header_row"], heads.get(p["tab"], (0, []))[1])}
    newest: dict[int, tuple[int, str]] = {}
    totals = set()
    for r, cells in sorted((x for x in rows if x[0] <= max(p["last_row"], p["header_row"] + 1)), key=lambda x: x[0]):
        for c, f in enumerate(cells[:MAX_COLS]):
            if isinstance(f, str) and f.lstrip().startswith("="):
                if r > p["header_row"] and _is_total(f, c):
                    totals.add(c)
                else:
                    newest[c] = (r, f)
    tabs, sheets, elsewhere = {}, {}, False
    wide = None
    known = {c["col"]: c for c in p["columns"]}
    for c, (r, f) in sorted(newest.items()):
        one = known.get(fms_layout.column(c)) or {}
        said = told(f, r, p["tab"], heads, top, one.get("holds", ""))
        if one:
            one.update(how=said["how"], formula=said["formula"])
        tabs.update(dict.fromkeys(said["tabs"]))
        sheets.update(dict.fromkeys(said["sheets"]))
        elsewhere = elsewhere or said["elsewhere"]
    form = p["is"] == "Answers of a form"
    for c in p["columns"]:
        i = _index(c["col"])
        if i in newest:
            wide = c["col"] if _WIDE.match(newest[i][1]) else None
        elif wide:
            c["how"] = f"Beside the formula in column {wide}, which can fill it"
        elif c["filled"] or c.get("errors"):
            c["how"] = ("From the form" if form else "Typed in") + (", with a total in the sheet" if i in totals else "")
        else:
            c["how"] = "Nothing in it yet"
    p.update({"from": list(tabs), "sheets": list(sheets), "elsewhere": elsewhere})
    if p["is"].startswith("A list"):
        filled = [c for c in p["columns"] if c["filled"] or c.get("errors")]
        if elsewhere and _index(filled[0]["col"] if filled else "A") in newest:
            p["is"] = "Rows from another Google Sheet"
        elif filled and sum("formula" in c or c["how"].startswith("Beside") for c in filled) * 2 > len(filled):
            p["is"] = "A report"


def bind(pages: list[dict]) -> list[dict]:
    """The same pages, each with the tabs that take data from it."""
    for p in pages:
        p["used_by"] = [q["tab"] for q in pages if p["tab"] in q.get("from", []) and q is not p]
    return pages
