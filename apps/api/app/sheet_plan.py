"""Turn a sheet-edit intent into exact cells, or say what is missing.

Pure code: no Google, no database. The model describes *which* rows and *what* to set in words and headings;
this module finds the real rows and columns so the model never writes a cell address itself.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

MAX_ROWS = 50
_OPS = ("<=", ">=", "!=", "<", ">", "=")
_NUMBER_JUNK = re.compile(r"[₹,%\s]")


@dataclass
class Cell:
    cell: str  # A1 with tab, e.g. "Sheet1!C5"
    row: int
    key: str
    column: str
    before_value: str
    before_formula: str  # "" when the cell holds no formula
    after: str


@dataclass
class NeedsInput:
    reason: str  # column | rows_ambiguous | rows_none | too_many | duplicate_heading | bad_formula | bad_change
    options: list[str]


def norm(text) -> str:
    return re.sub(r"[\s_\-]+", " ", str(text or "")).strip().lower()


def col_letters(index: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA."""
    out, n = "", index + 1
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


# One token of a formula: text in quotes, a tab name in quotes, or a cell reference (LOG10( is a function, A1! a tab).
_TOKEN = re.compile(r"\"(?:[^\"]|\"\")*\"|'(?:[^']|'')*'|(?<![\w.$])(\$?[A-Z]{1,3})(\$?)(\d+)(?![\w.(!])", re.I)


def shifted(formula: str, by: int) -> str:
    """A formula as Google Sheets copies it `by` rows down: rows without a $ move along. ValueError when one would leave
    the sheet."""
    if not formula.startswith("="):
        return formula

    def move(m: re.Match) -> str:
        if not m[3] or m[2]:
            return m[0]
        if (row := int(m[3]) + by) < 1:
            raise ValueError(f"{m[0]} would leave the sheet")
        return f"{m[1]}{row}"
    return _TOKEN.sub(move, formula)


def _number(v) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(_NUMBER_JUNK.sub("", str(v)))
    except ValueError:
        return None


def _at(grid: list[list], r: int, c: int):
    row = grid[r] if r < len(grid) else []
    return row[c] if c < len(row) else ""


def _parse_where(text: str) -> tuple[str, str, str] | None:
    m = re.match(r"(?i)^\s*(.+?)\s+contains\s+(.+?)\s*$", text or "")
    if m:
        return m.group(1), "contains", m.group(2).strip("'\"")
    for op in _OPS:
        if op in (text or ""):
            col, _, value = text.partition(op)
            if col.strip() and value.strip():
                return col.strip(), op, value.strip().strip("'\"")
    return None


def build(tab: str, header: list[str], values: list[list[str]], raw: list[list], formulas: list[list[str]],
          header_row: int, changes: list[dict]) -> tuple[list[Cell], list[str]] | NeedsInput:
    """values/raw/formulas are the data rows below `header_row` (display text, unformatted, formula text)."""
    headings = [h for h in header if str(h).strip()]

    def column(name: str) -> int | NeedsInput:
        hits = [i for i, h in enumerate(header) if norm(h) and norm(h) == norm(name)]
        if len(hits) > 1:
            return NeedsInput("duplicate_heading", [f"{header[i]} ({col_letters(i)})" for i in hits])
        return hits[0] if hits else NeedsInput("column", headings)

    def sheet_row(i: int) -> int:
        return header_row + 1 + i

    def label(i: int, c: int) -> str:
        return f"{_at(values, i, c)} (row {sheet_row(i)})"

    filled = [i for i in range(len(values)) if any(str(v).strip() for v in values[i])]
    cells: list[Cell] = []
    warnings: list[str] = []
    rows_touched: set[int] = set()
    seen: set[str] = set()
    skipped = over_formula = formula_change = 0

    for ch in changes or []:
        rows, sets = (ch or {}).get("rows") or {}, (ch or {}).get("set") or {}
        if not isinstance(rows, dict) or not isinstance(sets, dict) or not sets:
            return NeedsInput("bad_change", ['{"rows": {...}, "set": {"<column>": "<value>"}}'])
        targets: list[int] = []
        key_col = 0
        if rows.get("new_row"):
            new_i = (filled[-1] + 1) if filled else 0
            targets = [new_i]
        elif isinstance(rows.get("match"), dict) and rows["match"]:
            wanted = []
            for name, val in rows["match"].items():
                c = column(name)
                if isinstance(c, NeedsInput):
                    return c
                wanted.append((c, norm(val)))
            key_col = wanted[0][0]
            targets = [i for i in filled if all(norm(_at(values, i, c)) == v for c, v in wanted)]
            if len(targets) > 1:
                return NeedsInput("rows_ambiguous", [label(i, key_col) for i in targets])
            if not targets:
                c, v = wanted[0]
                return NeedsInput("rows_none", [label(i, c) for i in filled if v and v in norm(_at(values, i, c))][:10])
        elif isinstance(rows.get("where"), str):
            parsed = _parse_where(rows["where"])
            if not parsed:
                return NeedsInput("bad_change", ["where is like 'Score < 50', 'Status = Active' or 'Name contains Kumar'"])
            name, op, want = parsed
            c = column(name)
            if isinstance(c, NeedsInput):
                return c
            for i in filled:
                shown, rv = _at(values, i, c), _at(raw, i, c)
                if op == "contains":
                    ok = norm(want) in norm(shown)
                elif op in ("=", "!="):
                    a, b = _number(rv), _number(want)
                    same = (a == b) if a is not None and b is not None else norm(shown) == norm(want)
                    ok = same if op == "=" else not same
                else:
                    a, b = _number(rv), _number(want)
                    if a is None or b is None:
                        skipped += 1
                        continue
                    ok = {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]
                if ok:
                    targets.append(i)
        else:
            return NeedsInput("bad_change", ["rows needs match, where or new_row"])

        for name, after in sets.items():
            c = column(name)
            if isinstance(c, NeedsInput):
                return c
            for i in targets:
                text = str(after if after is not None else "")
                if "{row}" in text and not text.startswith("="):
                    return NeedsInput("bad_formula", ["start the formula with '=', for example =B{row}*0.4"])
                text = text.replace("{row}", str(sheet_row(i)))
                address = f"{tab}!{col_letters(c)}{sheet_row(i)}"
                if address in seen:
                    return NeedsInput("bad_change", [f"{address} is changed twice"])
                seen.add(address)
                before_formula = str(_at(formulas, i, c))
                before_formula = before_formula if before_formula.startswith("=") else ""
                if before_formula:
                    if text.startswith("="):
                        formula_change += 1
                    else:
                        over_formula += 1
                if rows.get("new_row"):
                    first = sets.get(header[0]) if header else None
                    key = str(first or next((v for k, v in sets.items() if norm(k) == norm(header[0])), "(new row)"))
                else:
                    key = str(_at(values, i, key_col))
                cells.append(Cell(address, sheet_row(i), key, header[c], str(_at(values, i, c)), before_formula, text))
                rows_touched.add(i)

    if len(rows_touched) > MAX_ROWS:
        return NeedsInput("too_many", [f"{len(rows_touched)} rows; at most {MAX_ROWS} at a time"])
    if skipped:
        warnings.append(f"{skipped} {'row' if skipped == 1 else 'rows'} skipped (no number there)")
    if over_formula:
        warnings.append(f"{over_formula} cells will have their formula replaced by a value")
    if formula_change:
        warnings.append(f"{formula_change} cells will get another formula")
    return cells, warnings
