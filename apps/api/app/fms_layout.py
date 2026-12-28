"""Find the stage blocks of an FMS sheet and turn its rows into stage-jobs. Pure: works on a grid of cells.

Layouts in use at BSM (skills/fms.md):
  A: a label row above each block, "S3 - CRR - CRM team" (stage, name, doer), then Plan | Actual | Status ...
  B: rows "STEP n" / What / Who / How / When above each block, then Planned | Actual | Remarks ...
  C: the stage is in the headings themselves: S1_Planned | S1_Actual, Planned_Time_S1, "Grey check PLANNED", ...
  Checklist: one row per task: Name | Email | Department | Task ID | Freq | Task | Planned | Actual | Status
A block starts at a Plan heading and runs to the next one; it must have an Actual column.
"""

import calendar
import re
from datetime import date, timedelta

from .dept_score import StageJob

READER = 3  # one more whenever `detect` learns to find more: saved layouts of older readers are looked at once again
SERIAL_EPOCH = date(1899, 12, 30)  # Google Sheets day 0
YEARS = (2000, 2079)  # a date outside these is a typing mistake
SCAN_ROWS = 30  # the header row is looked for in this many top rows
TOP_ROWS = 40  # cells in these rows show what a column without a clear heading holds (departments.HEAD_ROWS)
_WHEN = r"(?:[\s\-_/.&()]*(?:date|dt|time|timestamp|and|due)\b)*[\s.)]*$"  # "Plan Dt", "Planned Date & Time", ...
PLAN = re.compile(r"^plan(ned)?\b" + _WHEN, re.I)
PLAN_TIME = re.compile(r"^plan(ned)?[\s\-_.]*time[\s.]*$", re.I)
ACTUAL = re.compile(r"^actual\b" + _WHEN, re.I)
COMPLETED = re.compile(r"^complet(?:ed?|ion)\b" + _WHEN, re.I)  # stands for Actual only where dates are in it
# The same words inside a longer heading; "_" joins words there, so \b does not do.
_B, _E = r"(?<![^\W_])", r"(?![^\W_])"
PLAN_IN = re.compile(rf"{_B}plan(?:ned)?{_E}", re.I)
ACTUAL_IN = re.compile(rf"{_B}(?:actual|last[\s_]+connected){_E}", re.I)
TIME_WORD = {"date", "dt", "time", "timestamp", "and", "due"}
NO_STAGE = re.compile(rf"%|{_B}(?:week|month|year|today|total|qty|quantity|target|score|count|budget){_E}|{_B}by[\s_.]*$"
                      rf"|{_B}(?:plan(?:ned)?|actual)[\s_.]*(?:name|no|number|id|type){_E}", re.I)
STATUS = re.compile(r"^(status|remarks?)\b", re.I)
STATUS_IN = re.compile(rf"{_B}(?:status|remarks?){_E}", re.I)
KEY_HINT = re.compile(r"\b(key|lot|order|po|indent|item|party|quality)\b", re.I)
KEY_MORE = re.compile(r"\b(unique|id|code|marka|markha|name|machine|voucher|cheque|ticket|particulars?|tasks?)\b|क्या काम", re.I)
NO_KEY = re.compile(r"\b(date|time|timestamp|freq|frequency|count|qty)\b", re.I)
STEP = re.compile(r"^((?:step|stage)\s*-?\s*\d+)\s*[-–:]?\s*(?:what\s*[:\-–]\s*)?(.*)$", re.I)
STEP_WORD = re.compile(r"^(step|stage)\s*[-–:.]?$", re.I)
LABEL_A = re.compile(r"^S\d+\b", re.I)
HELPER = re.compile(r"^col(umn)?\s*\d+$", re.I)  # column numbers written above the headings for a formula
DOER = re.compile(r"^doer(\s*name)?$", re.I)
PERSON = re.compile(r"^(?:doer|accountable person|responsible person|person responsible|auditor)(?:\s*[-–/]?\s*(?:doer)?\s*(?:name)?)?$", re.I)
ROLE = re.compile(r"accountable person|responsible person|person responsible", re.I)
TASK_ID, TASK = re.compile(r"^(task\s*)?id$", re.I), re.compile(r"^tasks?$", re.I)
DASH = re.compile(r"\s+[-–—]\s+")
KV = re.compile(r"^(what|who|how|when)\s*[:\-–]\s*(.+)$", re.I)
NO_VALUE = {"", "-", "–", "na", "n/a"}
NUMBERS = re.compile(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2}|\d{4})\b")
# What the rows above the blocks are called in column A, besides What / Who.
WHAT_ROW = {"what", "stage", "stage name", "step", "step name", "task", "activity", "process", "work"}
WHO_ROW = {"who", "doer", "doer name", "responsible", "responsible person", "person"}
OTHER_ROW = {"how", "when", "tat", "time", "target", "link", "status"}
MAX_NAME = 90
MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_abbr) if m} | \
         {m.lower(): i for i, m in enumerate(calendar.month_name) if m}


def _text(v) -> str:
    return re.sub(r"\s+", " ", "" if v is None else str(v)).strip()


def _cell(values: list[list], r: int, c: int):
    return values[r][c] if 0 <= r < len(values) and 0 <= c < len(values[r]) else ""


def _make(y: int, m: int, d: int) -> date | None:
    if y < 100:
        y += 2000
    if not YEARS[0] <= y <= YEARS[1]:
        return None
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
        day = SERIAL_EPOCH + timedelta(days=int(v)) if 0 < v < 80000 else SERIAL_EPOCH
        return day if YEARS[0] <= day.year <= YEARS[1] else None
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


def days_only(v) -> bool:
    """A formula that adds days to an empty cell: 3, or as the sheet shows it, 02/01/1900."""
    if isinstance(v, bool):
        return False
    if isinstance(v, (int, float)):
        return 0 <= v < 100
    return bool(m := NUMBERS.match(_text(v))) and m[3] in ("1899", "1900")


def broken(v) -> bool:
    """A cell that should be a date, is not, and is not a word either: "#REF!", "12/004/2026", 736. Words ("Not Required",
    "Pending") are what people write on purpose, and the company's own score skips them too."""
    text = _text(v)
    return text.lower() not in NO_VALUE and not days_only(v) and (text.startswith("#") or any(ch.isdigit() for ch in text))


def _holds_dates(values: list[list], h: int, c: int) -> int:
    """What the top rows below a heading hold: 1 more dates than anything else, -1 more of something else, 0 nothing."""
    cells = [v for r in range(h + 1, min(TOP_ROWS, len(values))) if _text(v := _cell(values, r, c)).lower() not in NO_VALUE]
    dates = sum(1 for v in cells if parse_date(v) or parse_date(v, True))
    other = sum(1 for v in cells if broken(v) and not str(v).startswith("#")) - dates
    return 1 if dates > max(other, 0) else -1 if other > 0 else 0


def _words(heading: str) -> set[str]:
    """What a heading says besides Plan / Actual and date words: "S1_Followup_Planned" -> {"s1", "followup"}."""
    rest = ACTUAL_IN.sub(" ", PLAN_IN.sub(" ", heading)).lower()
    return {w for w in re.split(r"[\W_]+", rest) if w and w not in TIME_WORD}


def _pair_up(values: list[list], h: int, header: list[str]) -> tuple[list[tuple[int, int]], list[int]]:
    """(Plan column, Actual column) of every stage in this heading row, and the plain Plan columns without an Actual."""
    width = len(header)
    plain = [c for c, v in enumerate(header) if PLAN.match(v)]
    # "Planned Date | Planned Time | Actual Date ..." is one stage.
    plain = [c for c in plain if not (PLAN_TIME.match(header[c]) and c - 1 in plain and not PLAN_TIME.match(header[c - 1]))]
    named = [c for c, v in enumerate(header) if PLAN_IN.search(v) and not PLAN.match(v) and not NO_STAGE.search(v)]
    actuals = [c for c, v in enumerate(header) if ACTUAL.match(v) or ACTUAL_IN.search(v) and not NO_STAGE.search(v)]
    pairs: dict[int, int] = {}

    def take(plans: list[int], stops: list[int], fits) -> None:
        for c in plans:
            end = min((x for x in stops if x > c), default=width)
            a = next((k for k in actuals if c < k < end and k not in pairs.values() and fits(_words(header[c]), _words(header[k]))), None)
            if c not in pairs and a is not None and (c in plain or _holds_dates(values, h, c) >= 0):
                pairs[c] = a
    every = sorted(plain + named)
    take(named, every, lambda p, a: p and a and (p <= a or a <= p))  # "S1_Planned" with "S1_Actual"
    take(plain, sorted(plain + list(pairs)), lambda p, a: not a)
    take(plain, sorted(plain + list(pairs)), lambda p, a: True)
    take(named, every, lambda p, a: not p or not a)  # "Next follow up / plan date" with "Actual Date"
    for c in plain + [c for c in named if c not in pairs]:  # no Actual at all: a completion date, when dates are in it
        end = min((x for x in every if x > c), default=width)
        done = next((k for k in range(c + 1, end) if COMPLETED.match(header[k])), None)
        if c not in pairs and done is not None and _holds_dates(values, h, done) == 1 and _holds_dates(values, h, c) == 1:
            pairs[c] = done
    for a in actuals:  # its Plan heading was deleted by mistake: dates stand left of it under an empty heading
        if a and a not in pairs.values() and not header[a - 1] and _holds_dates(values, h, a - 1) == 1:
            pairs[a - 1] = a
    numbered = [c for c in named if _own_name(header[c], "")[0]]
    for c in plain + numbered:  # the same for the Actual heading
        if c not in pairs and c + 1 < width and not header[c + 1] and _holds_dates(values, h, c + 1) == 1 and _holds_dates(values, h, c) == 1:
            pairs[c] = c + 1
    if any(c in pairs for c in plain):  # stages named above their block: a pair of dates with no name is not one more
        above = {c for c in pairs for r in range(h) for k in range(c, pairs[c] + 1) if (t := _text(_cell(values, r, k))) and not HELPER.match(t)}
        pairs = {c: a for c, a in pairs.items() if c not in named or c in numbered or c in above}
    # A stage cannot begin in the first column, nor right before the next Plan.
    alone = [c for c in plain + numbered if c not in pairs and c and c + 1 not in pairs]
    return sorted(pairs.items()), sorted(alone)


def _find_header(values: list[list], scan_rows: int) -> int:
    """The row with the most stages; when no row has a whole one, the row with the most Plan headings."""
    best, best_n = -1, (0, 0)
    for r in range(min(scan_rows, len(values))):
        header = [_text(v) for v in values[r]]
        plans = sum(1 for v in header if PLAN.match(v))
        if plans or any(PLAN_IN.search(v) or ACTUAL_IN.search(v) for v in header):
            n = (len(_pair_up(values, r, header)[0]), plans)
            if n > best_n:
                best, best_n = r, n
    if best < 0:
        raise ValueError("No stage blocks found: the top rows have no 'Plan' / 'Planned' header.")
    return best


def _short(text: str) -> str:
    text = text.strip(" \"'-–:")
    return text if len(text) <= MAX_NAME else text[:MAX_NAME].rsplit(" ", 1)[0] + "…"


def _labels(values: list[list], h: int, c0: int, c1: int, first_plan: int) -> tuple[str, str, str]:
    """(step, what is done, who does it) from the rows above the header, within this block's columns. Rows that are not
    called What, Who or the like come in that order: what is done, then who does it."""
    step = what = who = ""
    named, plain = False, []
    for r in range(h):
        cells = [t for c in range(c0, c1) if (t := _text(_cell(values, r, c))) and not HELPER.match(t)]
        row_label = next((_text(_cell(values, r, c)) for c in range(first_plan) if _text(_cell(values, r, c))), "")
        if cells and cells[0].lower() in ("what", "who", "how", "when"):  # the row's name again, inside the block
            row_label = row_label or cells[0]
            cells = cells[1:]
        if not cells:
            continue
        text = cells[0]
        row_name = " ".join(re.sub(r"[^a-z ]", " ", row_label.lower()).split())
        if m := KV.match(text):
            key, val = m[1].lower(), m[2].strip()
            what, who = (val, who) if key == "what" else (what, val) if key == "who" else (what, who)
            named = True
        elif row_name in WHO_ROW:
            who, named = text, True
        elif row_name in OTHER_ROW:
            continue
        elif m := STEP.match(text):
            step, what = re.sub(r"\s*-?\s*(?=\d)", " ", m[1].upper(), count=1), (m[2].strip() or what)
        elif (m := STEP_WORD.match(text)) and len(cells) > 1 and re.fullmatch(r"\d+(\.0)?", cells[1]):
            step = f"{m[1].upper()} {int(float(cells[1]))}"
        elif LABEL_A.match(text):
            parts = [p.strip() for p in DASH.split(text) if p.strip()]
            if len(parts) >= 3:
                return "", " - ".join(parts[:-1]), parts[-1]
            if len(parts) == 2:
                return "", parts[0], parts[1]
            step = text if len(text) <= 4 else step
            what = what if len(text) <= 4 else text
        elif row_name in WHAT_ROW:
            what, named = text, True
        elif re.search(r"[^\W\d_]{3}", text) and parse_date(text) is None:
            plain.append(text)
    if not what and plain:
        what = plain.pop(0)
        if not who and not named and plain and len(plain[0]) <= MAX_NAME:
            who = plain[0]
    return step, _short(what), _short(who)


def _first_labels(values: list[list], h: int, c0: int, c1: int, others: list[tuple[str, str, str]]) -> tuple[str, str, str]:
    """`_labels` of the first stage. When it names no doer and most `others` do, its title and doer may stand at the start of the
    row, above the row's own columns: they are taken when a doer comes out of it."""
    own = _labels(values, h, c0, c1, c0)
    if own[2] or 2 * sum(1 for x in others if x[2]) <= len(others):
        return own
    grid = []
    for row in values[:h]:
        start = next((t for v in row[:c0] if (t := _text(v))), "")
        word = " ".join(re.sub(r"[^a-z ]", " ", start.lower()).split())
        if word in WHAT_ROW | WHO_ROW | OTHER_ROW and not STEP.match(start):
            return own  # the rows are named there, so nothing else is
        block = row[c0:c1]
        grid.append(block if any(_text(v) for v in block) else [start])
    found = _labels(grid, h, 0, c1 - c0, 0)
    return found if found[2] else own


def _own_name(plan: str, actual: str) -> tuple[str, str]:
    """(stage number, name) that the headings themselves carry: "S1_Planned" -> ("S1", ""), "Grey check PLANNED" -> ("", "Grey check")."""
    words = _words(plan) or _words(actual)
    if number := next((w.upper() for w in sorted(words) if re.fullmatch(r"s\d+", w)), ""):
        return number, ""
    m = PLAN_IN.search(plan)
    if not words or not m or not (_words(actual) or _words(plan[:m.start()])):
        return "", ""
    text = _text(re.sub(rf"{_B}(?:date|time|dt){_E}", " ", PLAN_IN.sub(" ", plan), flags=re.I).replace("_", " ")).strip(" /-–:.,")
    return "", _short(text.capitalize() if text.isupper() else text)


def _doer_columns(header: list[str], pairs: list[tuple[int, int]], ends: list[int], whos: list[str]) -> list[int | None]:
    """Per stage the column that names its doer in each row, None when only the label above the block does."""
    first = pairs[0][0]
    people = [c for c in range(first) if PERSON.match(header[c])]
    doers = [c for c in people if DOER.match(header[c])]
    # One "Doer" column before the stage blocks (a sheet with one row per task) is every stage's doer.
    shared = doers[0] if len(doers) == 1 else people[0] if len(people) == 1 and not any(whos) else None
    before = [p - 1 if p and PERSON.match(header[p - 1]) else None for p, _ in pairs]
    if before[0] is not None and sum(c is not None for c in before) > 1:  # each block begins with its doer
        return before

    def plain(text: str) -> str:
        return re.sub(r"\s*name$", "", " ".join(re.sub(r"[^a-z ]", " ", text.lower()).split()))
    out = []
    for (p, _), end, who in zip(pairs, ends, whos):
        role = ROLE.search(who)
        own = next((k for k in range(p + 1, end) if (DOER if who and not role else PERSON).match(header[k])), None)
        wanted = plain(role[0]) if role else plain(who)
        by_role = next((c for c in range(first) if wanted and plain(header[c]) == wanted
                        or role and ROLE.search(header[c]) and c in people), None)
        out.append(own if own is not None else by_role if by_role is not None else shared)
    return out


def _apart(names: list[str], doers: list[str]) -> list[str]:
    """Stages with the same name get their doer, then a number, so that they are not counted as one."""
    twice = {n for n in names if names.count(n) > 1}
    names = [f"{n} ({d})" if n in twice and d else n for n, d in zip(names, doers)]
    out: list[str] = []
    for n in names:
        same = names[:len(out)].count(n)
        out.append(f"{n} {same + 1}" if same else n)
    return out


def detect(values: list[list], scan_rows: int = SCAN_ROWS, title: str = "") -> dict:
    """The stage blocks of a tab; ValueError when it has none. `title`: what to call its only stage when nothing in the
    sheet names it (the tab's name). The answer names what a person should see, when there is any: "left_out" the stages
    without an Actual column (they can't be scored), "no_heading" the empty heading cells above a stage's dates."""
    h = _find_header(values, scan_rows)
    header = [_text(v) for v in values[h]]
    pairs, alone = _pair_up(values, h, header)
    if not pairs:
        c = next(c for c, v in enumerate(header) if PLAN.match(v)) if any(PLAN.match(v) for v in header) else None
        if c is None:
            raise ValueError("No stage blocks found: the top rows have no 'Plan' / 'Planned' header.")
        raise ValueError(f"No stage blocks found: the block at column {c + 1} ('{header[c]}') has no Actual column.")
    first = pairs[0][0]
    starts = sorted([p for p, _ in pairs] + alone)
    left = range(first)
    ids = [c for c in left if TASK_ID.match(header[c])], [c for c in left if TASK.match(header[c])]
    checklist = len(pairs) == 1 and all(ids)

    def end(c: int) -> int:
        return next((x for x in starts if x > c), len(header))
    labels = {c: _labels(values, h, c, end(c), first) for c in starts}
    labels[first] = _first_labels(values, h, first, end(first), [x for c, x in labels.items() if c > first])
    names = []
    for i, (p, a) in enumerate(pairs):
        step, what, _ = labels[p]
        number, own = _own_name(header[p], header[a])
        name = " - ".join(x for x in (step or number, what or own) if x)
        names.append("Checklist" if checklist else (title or name if len(pairs) == 1 and name == own else name) or f"Stage {starts.index(p) + 1}")
    names = _apart(names, [labels[p][2] for p, _ in pairs])
    doer_cols = _doer_columns(header, pairs, [end(p) for p, _ in pairs], [labels[p][2] for p, _ in pairs])
    if checklist and doer_cols[0] is None:
        doer_cols[0] = next((c for c in left if re.fullmatch(r"name", header[c], re.I)), 0)
    stages = []
    for i, (p, a) in enumerate(pairs):
        block = range(p + 1, end(p))
        status = next((k for k in block if STATUS.match(header[k])), None)
        if status is None:
            status = next((k for k in block if STATUS_IN.search(header[k])), None)
        stages.append({"name": names[i], "doer": labels[p][2], "doer_col": doer_cols[i], "plan_col": p, "actual_col": a, "status_col": status})
    hints = [c for c in left if KEY_HINT.search(header[c]) and not NO_KEY.search(header[c])]
    more = [c for c in left if not NO_KEY.search(header[c]) and KEY_MORE.search(header[c].replace("_", " ")) and c not in hints]
    keys = [ids[0][0], ids[1][0]] if checklist else [c for c in left if header[c].lower() == "key"] or sorted((hints + more)[:2]) or [0]
    signature = {f"{h + 1}:{c}": header[c] for s in stages
                 for c in (s["plan_col"], s["actual_col"], s["status_col"]) if c is not None and header[c]}
    left_out = [" - ".join(x for x in (labels[c][0] or _own_name(header[c], "")[0], labels[c][1]) if x) or f"Stage {starts.index(c) + 1}"
                for c in alone]
    empty = [{"cell": f"{column(c)}{h + 1}", "stage": s["name"]} for s in stages for c in (s["plan_col"], s["actual_col"]) if not header[c]]
    return {"header_row": h + 1, "data_row": h + 2, "key_cols": keys, "stages": stages, "signature": signature, "reader": READER,
            **({"left_out": left_out} if left_out else {}), **({"no_heading": empty} if empty else {})}


def pairs(layout: dict) -> set[tuple[int, int]]:
    return {(s["plan_col"], s["actual_col"]) for s in layout["stages"]}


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


def dates_order(values: list[list], layout: dict) -> bool:
    """This tab writes the month before the day (month_first), as far as its Plan and Actual cells tell."""
    return month_first(v for _, _, v in _date_cells(values, layout))


def filled(values: list[list], layout: dict) -> bool:
    """Something stands in a Plan or Actual cell."""
    return any(_text(v).lower() not in NO_VALUE for _, _, v in _date_cells(values, layout))


def words(values: list[list], layout: dict) -> dict[str, int]:
    """What people wrote in place of a date in the Plan and Actual cells ("not required"), and how often."""
    out: dict[str, int] = {}
    for _, _, v in _date_cells(values, layout):
        text = _text(v).lower()
        if text not in NO_VALUE and not broken(v) and parse_date(v) is None:
            out[text] = out.get(text, 0) + 1
    return dict(sorted(out.items(), key=lambda x: -x[1]))


def unread(values: list[list], layout: dict, limit: int = 5) -> list[dict]:
    """The cells that `extract` counts as unread: the first of each kind (digits do not make a new kind)."""
    order, seen, out, plan = dates_order(values, layout), set(), [], {}
    plans = {s["plan_col"] for s in layout["stages"]}
    of = {s["actual_col"]: s["plan_col"] for s in layout["stages"]}
    for r, c, v in _date_cells(values, layout):
        text, day = _text(v), parse_date(v, order)
        if c in plans:
            plan[c] = day
        kind = re.sub(r"\d", "9", text.lower())
        if day or not broken(v) or kind in seen or c in of and not plan[of[c]]:
            continue
        seen.add(kind)
        out.append({"cell": f"{column(c)}{r + 1}", "text": text[:60]})
        if len(out) == limit:
            break
    return out


def _same(cell, word: str) -> bool:
    return re.sub(r"\.0$", "", _text(cell)).casefold() == _text(word).casefold()


def _doer(values: list[list], r: int, s: dict) -> str:
    """Who does this stage of this row: on a condition that a person gave (fms_questions) its doer, else the name in the doer
    column, else the stage's own."""
    for rule in s.get("doer_rules") or []:
        if _same(_cell(values, r, rule["col"]), rule["is"]):
            return rule["doer"]
    return (_text(_cell(values, r, s["doer_col"])) if s.get("doer_col") is not None else "") or s["doer"]


def extract(values: list[list], layout: dict, system: str, tab: str = "") -> tuple[list[StageJob], int]:
    """One StageJob per (data row x stage) whose Plan is a date, and how many cells that should be a date could not be
    read. Words like "Not Required" are not counted (`words`), nor an Actual without a Plan date: there is no job."""
    jobs, unparsed = [], 0
    order = dates_order(values, layout)
    for r in range(layout["data_row"] - 1, len(values)):
        key = "|".join(_text(_cell(values, r, c)) for c in layout["key_cols"]) or str(r + 1)
        for s in layout["stages"]:
            raw_plan, raw_actual = _cell(values, r, s["plan_col"]), _cell(values, r, s["actual_col"])
            plan, actual = parse_date(raw_plan, order), parse_date(raw_actual, order)
            if plan is None:
                unparsed += broken(raw_plan)
                continue
            unparsed += actual is None and broken(raw_actual)
            jobs.append(StageJob(system=system, row_no=r + 1, row_key=key, stage=s["name"], doer=_doer(values, r, s),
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
