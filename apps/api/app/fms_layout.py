"""Find the stage blocks of an FMS sheet and turn its rows into stage-jobs. Pure: works on a grid of cells.

Two layouts are in use at BSM (skills/fms.md):
  A: a label row above each block, "S3 - CRR - CRM team" (stage, name, doer), then Plan | Actual | Status ...
  B: rows "STEP n" / What / Who / How / When above each block, then Planned | Actual | Remarks ...
A block starts at a Plan/Planned header and runs to the next one; it must have an Actual column.
"""

import calendar
import re
from datetime import date, timedelta

from .dept_score import StageJob

SERIAL_EPOCH = date(1899, 12, 30)  # Google Sheets day 0
SCAN_ROWS = 30  # the header row is looked for in this many top rows
_WHEN = r"(?:[\s\-_/.&()]*(?:date|dt|time|timestamp|and)\b)*[\s.)]*$"  # "Plan Dt", "Planned Date & Time", ...
PLAN = re.compile(r"^plan(ned)?\b" + _WHEN, re.I)
PLAN_TIME = re.compile(r"^plan(ned)?[\s\-_.]*time[\s.]*$", re.I)
ACTUAL = re.compile(r"^actual\b" + _WHEN, re.I)
STATUS = re.compile(r"^(status|remarks?)\b", re.I)
KEY_HINT = re.compile(r"\b(key|lot|order|po|indent|item|party|quality)\b", re.I)
STEP = re.compile(r"^(step\s*\d+)\s*[-–:]?\s*(?:what\s*[:\-–]\s*)?(.*)$", re.I)
LABEL_A = re.compile(r"^S\d+\b", re.I)
DOER = re.compile(r"^doer(\s*name)?$", re.I)
DASH = re.compile(r"\s+[-–—]\s+")
KV = re.compile(r"^(what|who|how|when)\s*[:\-–]\s*(.+)$", re.I)
NO_VALUE = {"", "-", "–", "na", "n/a"}
NUMBERS = re.compile(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2}|\d{4})\b")
# What the rows above the blocks are called in column A, besides What / Who.
WHAT_ROW = {"what", "stage", "stage name", "step", "step name", "task", "activity", "process", "work"}
WHO_ROW = {"who", "doer", "doer name", "responsible", "responsible person", "person"}
OTHER_ROW = {"how", "when", "tat", "time", "target", "link", "status"}
MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m} | \
         {m.lower(): i for i, m in enumerate(calendar.month_name) if m}


def _text(v) -> str:
    return re.sub(r"\s+", " ", "" if v is None else str(v)).strip()


def _cell(values: list[list], r: int, c: int):
    return values[r][c] if 0 <= r < len(values) and 0 <= c < len(values[r]) else ""


def _make(y: int, m: int, d: int) -> date | None:
    if y < 100:
        y += 2000
    try:
        return date(y, m, d)
    except ValueError:
        return None


def month_first(cells) -> bool:
    """These cells write 12/24/2026 for 24 December: some have a middle number over 12, and none a first one."""
    first = second = False
    for v in cells:
        if isinstance(v, str) and (m := NUMBERS.match(_text(v))):
            first, second = first or int(m[1]) > 12, second or int(m[2]) > 12
    return second and not first


def parse_date(v, months_first: bool = False) -> date | None:
    """Google serial numbers and text, day first (Indian order) unless told otherwise; anything else is None."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return SERIAL_EPOCH + timedelta(days=int(v)) if 20000 < v < 80000 else None
    s = _text(v)
    if s.lower() in NO_VALUE:
        return None
    if re.fullmatch(r"\d{5}(\.\d+)?", s):
        return parse_date(float(s))
    if m := re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})\b", s):
        return _make(int(m[1]), int(m[2]), int(m[3]))
    if m := NUMBERS.match(s):
        day, month = (int(m[2]), int(m[1])) if months_first else (int(m[1]), int(m[2]))
        return _make(int(m[3]), month, day)
    if m := re.match(r"^(\d{1,2})[ \-]([A-Za-z]{3,9})[ \-,]+(\d{2}|\d{4})\b", s):
        month = MONTHS.get(m[2].lower())
        return _make(int(m[3]), month, int(m[1])) if month else None
    if m := re.match(r"^([A-Za-z]{3,9}) (\d{1,2}),? (\d{4})\b", s):
        month = MONTHS.get(m[1].lower())
        return _make(int(m[3]), month, int(m[2])) if month else None
    return None


def _header_row(values: list[list], scan_rows: int) -> int:
    best, best_n = -1, 0
    for r in range(min(scan_rows, len(values))):
        n = sum(1 for v in values[r] if PLAN.match(_text(v)))
        if n > best_n:
            best, best_n = r, n
    if best < 0:
        raise ValueError("No stage blocks found: the top rows have no 'Plan' / 'Planned' header.")
    return best


def _labels(values: list[list], h: int, c0: int, c1: int, first_plan: int) -> tuple[str, str]:
    """Stage name and doer from the rows above the header, within this block's columns. With no row called What,
    Stage or the like, the nearest words above the block are its name."""
    step = what = who = title = ""
    for r in range(h):
        text = next((_text(_cell(values, r, c)) for c in range(c0, c1) if _text(_cell(values, r, c))), "")
        row_label = next((_text(_cell(values, r, c)) for c in range(first_plan) if _text(_cell(values, r, c))), "")
        if not text:
            continue
        row_name = " ".join(re.sub(r"[^a-z ]", " ", row_label.lower()).split())
        if m := KV.match(text):
            key, val = m[1].lower(), m[2].strip()
            what, who = (val, who) if key == "what" else (what, val) if key == "who" else (what, who)
        elif row_name in WHAT_ROW | WHO_ROW | OTHER_ROW:
            if row_name in WHAT_ROW:
                what = text
            elif row_name in WHO_ROW:
                who = text
        elif m := STEP.match(text):
            step, what = m[1].upper(), (m[2].strip() or what)
        elif LABEL_A.match(text):
            parts = [p.strip() for p in DASH.split(text) if p.strip()]
            if len(parts) >= 3:
                return " - ".join(parts[:-1]), parts[-1]
            return parts[0], (parts[1] if len(parts) > 1 else "")
        elif re.search(r"[^\W\d_]{3}", text) and parse_date(text) is None:
            title = text
    name = " - ".join(p for p in (step, what) if p)
    return name or title, who


def detect(values: list[list], scan_rows: int = SCAN_ROWS) -> dict:
    """The stage blocks of a tab; ValueError when it has none. A stage without an Actual column can't be scored: it is
    named in "left_out" (the key is there only then), so that the person setting the system up sees it."""
    h = _header_row(values, scan_rows)
    header = [_text(v) for v in values[h]]
    plans = [c for c, v in enumerate(header) if PLAN.match(v)]
    # "Planned Date | Planned Time | Actual Date ..." is one stage.
    plans = [c for c in plans if not (PLAN_TIME.match(header[c]) and c - 1 in plans and not PLAN_TIME.match(header[c - 1]))]
    # One "Doer" column before the stage blocks (a sheet with one row per task) is every stage's doer.
    left_doers = [c for c in range(plans[0]) if DOER.match(header[c])] if plans else []
    shared_doer = left_doers[0] if len(left_doers) == 1 else None
    stages, left_out = [], []
    for i, c in enumerate(plans):
        end = plans[i + 1] if i + 1 < len(plans) else len(header)
        actual = next((k for k in range(c + 1, end) if ACTUAL.match(header[k])), None)
        name, doer = _labels(values, h, c, end, plans[0])
        if actual is None:
            left_out.append(name or f"Stage {i + 1}")
            continue
        status = next((k for k in range(c + 1, end) if STATUS.match(header[k])), None)
        doer_col = next((k for k in range(c + 1, end) if DOER.match(header[k])), shared_doer)
        stages.append({"name": name or f"Stage {i + 1}", "doer": doer, "doer_col": doer_col, "plan_col": c,
                       "actual_col": actual, "status_col": status})
    if not stages:
        raise ValueError(f"No stage blocks found: the block at column {plans[0] + 1} ('{header[plans[0]]}') has no Actual column.")
    left = range(plans[0])
    keys = [c for c in left if header[c].lower() == "key"] or [c for c in left if KEY_HINT.search(header[c])][:2] or [0]
    signature = {f"{h + 1}:{c}": header[c] for s in stages
                 for c in (s["plan_col"], s["actual_col"], s["status_col"]) if c is not None}
    return {"header_row": h + 1, "data_row": h + 2, "key_cols": keys, "stages": stages, "signature": signature,
            **({"left_out": left_out} if left_out else {})}


def check(values: list[list], layout: dict) -> bool:
    """True while the saved header cells still say the same thing (no column inserted or moved)."""
    for pos, text in layout.get("signature", {}).items():
        r, c = (int(x) for x in pos.split(":"))
        if _text(_cell(values, r - 1, c)).casefold() != _text(text).casefold():
            return False
    return True


def _date_cells(values: list[list], layout: dict):
    """(row, column, cell) of every Plan and Actual in the data rows."""
    for r in range(layout["data_row"] - 1, len(values)):
        for s in layout["stages"]:
            for c in (s["plan_col"], s["actual_col"]):
                yield r, c, _cell(values, r, c)


def column(c: int) -> str:
    """0 -> A, 26 -> AA."""
    out = ""
    while c >= 0:
        c, out = c // 26 - 1, chr(65 + c % 26) + out
    return out


def unread(values: list[list], layout: dict, limit: int = 5) -> list[dict]:
    """Plan / Actual cells that hold something that is not a date: the first of each kind (digits do not make a new kind)."""
    order, seen, out = month_first(v for _, _, v in _date_cells(values, layout)), set(), []
    for r, c, v in _date_cells(values, layout):
        text = _text(v)
        kind = re.sub(r"\d", "9", text.lower())
        if text.lower() in NO_VALUE or kind in seen or parse_date(v, order) is not None:
            continue
        seen.add(kind)
        out.append({"cell": f"{column(c)}{r + 1}", "text": text[:60]})
        if len(out) == limit:
            break
    return out


def extract(values: list[list], layout: dict, system: str, tab: str = "") -> tuple[list[StageJob], int]:
    """One StageJob per (data row x stage) whose Plan is a date, and how many date cells could not be read."""
    jobs, unparsed = [], 0
    order = month_first(v for _, _, v in _date_cells(values, layout))
    for r in range(layout["data_row"] - 1, len(values)):
        key = "|".join(_text(_cell(values, r, c)) for c in layout["key_cols"]) or str(r + 1)
        for s in layout["stages"]:
            raw_plan, raw_actual = _cell(values, r, s["plan_col"]), _cell(values, r, s["actual_col"])
            plan, actual = parse_date(raw_plan, order), parse_date(raw_actual, order)
            unparsed += sum(1 for raw, got in ((raw_plan, plan), (raw_actual, actual))
                            if got is None and _text(raw).lower() not in NO_VALUE)
            if plan is None:
                continue
            doer = _text(_cell(values, r, s["doer_col"])) if s.get("doer_col") is not None else ""
            jobs.append(StageJob(system=system, row_no=r + 1, row_key=key, stage=s["name"], doer=doer or s["doer"],
                                 plan=plan, actual=actual, tab=tab))
    return jobs, unparsed


def health(values: list[list], layout: dict) -> dict:
    """Problems the playbook says to look for, counted in the data rows: a Next Stage the Rules tab could not find
    ("CHECK STATUS") and rows the sheet itself marks as duplicates."""
    check = dup = rows = 0
    for r in range(layout["data_row"] - 1, len(values)):
        cells = [_text(v).upper() for v in (values[r] if r < len(values) else [])]
        if not any(cells):
            continue
        rows += 1
        check += sum(1 for v in cells if v == "CHECK STATUS")
        dup += 1 if "DUPLICATE" in cells else 0
    return {"check_status": check, "duplicate": dup, "rows": rows}
