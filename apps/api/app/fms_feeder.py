"""What the company's own score counts. Pure: works on the formulas of a sheet's "Data Feeder" tab.

That tab copies the Plan and Actual of every job from the work tabs, for example
    =ARRAYFORMULA({ QUERY(FMS!A8:BF900, "SELECT H, I WHERE NOT(H IS NULL)"); QUERY(FMS!A8:BF900, "SELECT M, N ...") })
so its formulas say which tabs and which columns the company itself counts.
"""

import re

SCORE_TAB = re.compile(r"^\s*data\s*feeder", re.I)  # the company's own scores, with their jobs copied from the work tabs
SCORE_HEAD = re.compile(r"^\s*current\s+week\s+planned\b", re.I)  # a heading of that tab, whatever its name is
SCAN_ROWS = 12  # the scores stand in the first rows
SCAN = "A1:Z40"  # the formulas that copy the jobs stand below them, in the first row of the list
REF = re.compile(r"(?:'((?:[^']|'')+)'|([^\W\d][\w.]*))!\$?([A-Z]{1,3})\$?\d*:\$?([A-Z]{1,3})\$?\d*")
SELECT = re.compile(r"\"\s*select\s+(.*?)\s+where\b", re.I | re.S)
COLUMN = re.compile(r"^(?:Col(\d+)|([A-Z]{1,3}))$", re.I)


def index(letters: str) -> int:
    """A -> 0, AA -> 26."""
    n = 0
    for ch in letters.upper():
        n = n * 26 + ord(ch) - 64
    return n - 1


def _selected(query: str, first: int) -> list[int]:
    """The columns a "SELECT H, I" or "SELECT Col1, Col2" names; a label before them is not one."""
    out = []
    for item in query.split(","):
        if m := COLUMN.match(item.strip()):
            out.append(first + int(m[1]) - 1 if m[1] else index(m[2]))
    return out


def _pairs(formula: str) -> list[tuple[str, int, int]]:
    """(tab, Plan column, Actual column) of every part of one formula."""
    refs, out, run = list(REF.finditer(formula)), [], []
    for i, m in enumerate(refs):
        tab = (m[1] or m[2]).replace("''", "'")
        after = formula[m.end():refs[i + 1].start() if i + 1 < len(refs) else len(formula)]
        if s := SELECT.search(after):
            cols, run = _selected(s[1], index(m[3])), []
        elif m[3] == m[4]:  # single columns side by side: (Joining!J7:J, Joining!K7:K, ...)
            run.append((tab, index(m[3])))
            cols = [c for t, c in run if t == tab] if len(run) == 2 else []
            if after.strip() != ",":
                run = []
        else:
            cols, run = [], []
        if len(cols) >= 2:
            out.append((tab, cols[0], cols[1]))
    return out


def counted(formulas: list[list], tabs: list[str]) -> dict[str, list[tuple[int, int]]]:
    """Per tab of this sheet, the (Plan, Actual) columns its score formulas count, 0 = column A. Empty: they do not say."""
    own = {t.strip().casefold(): t for t in tabs}
    out: dict[str, list[tuple[int, int]]] = {}
    for row in formulas:
        for f in row:
            if not (isinstance(f, str) and f.startswith("=")):
                continue
            for name, plan, actual in _pairs(f):
                tab = own.get(name.strip().casefold())
                if tab and not is_score_name(tab) and (plan, actual) not in out.setdefault(tab, []):
                    out[tab].append((plan, actual))
    return {t: pairs for t, pairs in out.items() if pairs}


def is_score(tab: str, top: list[list]) -> bool:
    """The company's own score tab, by its name or by the headings in its first rows."""
    return is_score_name(tab) or any(isinstance(v, str) and SCORE_HEAD.match(v) for r in top[:SCAN_ROWS] for v in r)


def is_score_name(tab: str) -> bool:
    return bool(SCORE_TAB.match(tab))


def company(formulas: dict[str, list[list]], tabs: list[str]) -> dict[str, list[tuple[int, int]]]:
    """`counted` for the score tabs of a sheet ({tab: its formulas}): what the present one says, "Data Feeder" before an
    older "Data Feeder1"; the next one only when that says nothing."""
    for tab in sorted(formulas, key=lambda t: (len(t.strip()), t)):
        if out := counted(formulas[tab], tabs):
            return out
    return {}
