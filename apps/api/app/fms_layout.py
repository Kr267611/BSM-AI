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
PLAN = re.compile(r"^plan(ned)?(\s*date)?$", re.I)
ACTUAL = re.compile(r"^actual(\s*date)?$", re.I)
STATUS = re.compile(r"^(status|remarks?)\b", re.I)
KEY_HINT = re.compile(r"\b(key|lot|order|po|indent|item|party|quality)\b", re.I)
STEP = re.compile(r"^(step\s*\d+)\s*[-–:]?\s*(?:what\s*[:\-–]\s*)?(.*)$", re.I)
LABEL_A = re.compile(r"^S\d+\b", re.I)
DOER = re.compile(r"^doer(\s*name)?$", re.I)
DASH = re.compile(r"\s+[-–—]\s+")
KV = re.compile(r"^(what|who|how|when)\s*[:\-–]\s*(.+)$", re.I)
NO_VALUE = {"", "-", "–", "na", "n/a"}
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


def parse_date(v) -> date | None:
    """Google serial numbers and day-first text (Indian order); anything else is None."""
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
    if m := re.match(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2}|\d{4})\b", s):
        return _make(int(m[3]), int(m[2]), int(m[1]))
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
        raise ValueError("Stage blocks nahi mile: upar ki rows mein 'Plan' / 'Planned' header nahi hai.")
    return best


def _labels(values: list[list], h: int, c0: int, c1: int, first_plan: int) -> tuple[str, str]:
    """Stage name and doer from the rows above the header, within this block's columns."""
    step = what = who = ""
    for r in range(h):
        text = next((_text(_cell(values, r, c)) for c in range(c0, c1) if _text(_cell(values, r, c))), "")
        row_label = next((_text(_cell(values, r, c)) for c in range(first_plan) if _text(_cell(values, r, c))), "")
        if not text:
            continue
        if m := KV.match(text):
            key, val = m[1].lower(), m[2].strip()
            what, who = (val, who) if key == "what" else (what, val) if key == "who" else (what, who)
        elif row_label.lower() in {"what", "who", "how", "when"}:
            if row_label.lower() == "what":
                what = text
            elif row_label.lower() == "who":
                who = text
        elif m := STEP.match(text):
            step, what = m[1].upper(), (m[2].strip() or what)
        elif LABEL_A.match(text):
            parts = [p.strip() for p in DASH.split(text) if p.strip()]
            if len(parts) >= 3:
                return " - ".join(parts[:-1]), parts[-1]
            return parts[0], (parts[1] if len(parts) > 1 else "")
    name = " - ".join(p for p in (step, what) if p)
    return name, who


def detect(values: list[list], scan_rows: int = 12) -> dict:
    h = _header_row(values, scan_rows)
    header = [_text(v) for v in values[h]]
    plans = [c for c, v in enumerate(header) if PLAN.match(v)]
    # One "Doer" column before the stage blocks (a sheet with one row per task) is every stage's doer.
    left_doers = [c for c in range(plans[0]) if DOER.match(header[c])] if plans else []
    shared_doer = left_doers[0] if len(left_doers) == 1 else None
    stages = []
    for i, c in enumerate(plans):
        end = plans[i + 1] if i + 1 < len(plans) else len(header)
        actual = next((k for k in range(c + 1, end) if ACTUAL.match(header[k])), None)
        if actual is None:
            raise ValueError(f"Stage blocks nahi mile: column {c + 1} ('{header[c]}') ke block mein Actual column nahi hai.")
        status = next((k for k in range(c + 1, end) if STATUS.match(header[k])), None)
        name, doer = _labels(values, h, c, end, plans[0])
        doer_col = next((k for k in range(c + 1, end) if DOER.match(header[k])), shared_doer)
        stages.append({"name": name or f"Stage {i + 1}", "doer": doer, "doer_col": doer_col, "plan_col": c,
                       "actual_col": actual, "status_col": status})
    left = range(plans[0])
    keys = [c for c in left if header[c].lower() == "key"] or [c for c in left if KEY_HINT.search(header[c])][:2] or [0]
    signature = {f"{h + 1}:{c}": header[c] for s in stages
                 for c in (s["plan_col"], s["actual_col"], s["status_col"]) if c is not None}
    return {"header_row": h + 1, "data_row": h + 2, "key_cols": keys, "stages": stages, "signature": signature}


def check(values: list[list], layout: dict) -> bool:
    """True while the saved header cells still say the same thing (no column inserted or moved)."""
    for pos, text in layout.get("signature", {}).items():
        r, c = (int(x) for x in pos.split(":"))
        if _text(_cell(values, r - 1, c)).casefold() != _text(text).casefold():
            return False
    return True


def extract(values: list[list], layout: dict, system: str) -> tuple[list[StageJob], int]:
    """One StageJob per (data row x stage) whose Plan is a date, and how many date cells could not be read."""
    jobs, unparsed = [], 0
    for r in range(layout["data_row"] - 1, len(values)):
        key = "|".join(_text(_cell(values, r, c)) for c in layout["key_cols"]) or str(r + 1)
        for s in layout["stages"]:
            raw_plan, raw_actual = _cell(values, r, s["plan_col"]), _cell(values, r, s["actual_col"])
            plan, actual = parse_date(raw_plan), parse_date(raw_actual)
            unparsed += sum(1 for raw, got in ((raw_plan, plan), (raw_actual, actual))
                            if got is None and _text(raw).lower() not in NO_VALUE)
            if plan is None:
                continue
            doer = _text(_cell(values, r, s["doer_col"])) if s.get("doer_col") is not None else ""
            jobs.append(StageJob(system=system, row_no=r + 1, row_key=key, stage=s["name"], doer=doer or s["doer"],
                                 plan=plan, actual=actual))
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
