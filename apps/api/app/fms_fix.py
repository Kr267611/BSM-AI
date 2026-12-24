"""The FMS Bot finds what is wrong in a system's sheet and corrects cells, after an approval card.

fms_problems reads the sheet's tabs and says what no job can be read from, cell by cell (fms_faults). fms_fix_preview turns
"D4 should be 5 December" into exact cells and a card; fms_fix_apply writes only what that card shows (sheet_edit: checked
again, logged, Undo). A sheet from the shared folder is written as every other one there. A sheet that BSM AI reads with an
admin's own Google login is written only with the login of the person who asks: Google then decides whether they may.
"""

import asyncio
import json
import re
from dataclasses import asdict
from datetime import date

from . import access, departments, drive_edit, fms_chat, fms_faults, fms_feeder, fms_layout, google_login, sheet_edit, store
from .errors import ToolInputError
from .sheet_plan import MAX_ROWS, Cell, norm, shifted

MAX_PROBLEMS = 40
MAX_VOCABULARY = 12      # a column with at most so many different words has a fixed list of them (Status)
NEEDS = {"shared": ("company_data", access.VIEW, "the Company data module"),
         "mine": ("drive_changes", access.EDIT, "the Drive changes module (edit)")}
DAY = re.compile(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})(\s+\d{1,2}:\d{2}(?::\d{2})?)?")
SPILLS = re.compile(r"\b(ARRAYFORMULA|QUERY|FILTER|IMPORTRANGE|SORTN?|UNIQUE|MAP|BYROW|MAKEARRAY|SCAN|VSTACK|SEQUENCE|FLATTEN)\s*\(", re.I)

RUNNING: set[asyncio.Task] = set()  # sheets being read again after a change


# ---- fms_problems ------------------------------------------------------------------------------------

PROBLEMS_DESCRIPTION = (
    "What is wrong in the FMS sheets of the departments this person may see. Without 'system': every system that has a "
    "problem, from what was read last. With 'system': its sheet is read now and every fault is listed with its tab, column, "
    "cells and what it does to the score: dates that are mistyped, words in place of a date, formula errors (#REF!), dates "
    "that can't be right, empty headings, stages without an Actual column, and where the company's own score (Data Feeder) "
    "counts other columns, stages or tabs than BSM AI. To correct cells, people with FMS edit have fms_fix_preview.")
PROBLEMS_SCHEMA = {"type": "object", "additionalProperties": False, "properties": {
    "system": {**fms_chat._SYSTEM, "description": "System (sheet) name; empty = all systems, from their last reading"},
    "sheet": fms_chat._SHEET}}
NEXT = ("Say what is wrong and what you would write. To correct cells: fms_fix_preview with this system, tab, row numbers and "
        "column letters. A mistyped date: ask when it is not clear which day was meant. A formula error: same_as_row with a row "
        "whose formula works. Faults in the company's own score tab are for the person who keeps that sheet.")


async def fms_problems(args: dict) -> dict:
    mine = fms_chat._mine()
    if not str(args.get("system") or "").strip():
        return await asyncio.to_thread(_overview, mine)
    s = fms_chat._sheet_of(fms_chat._system(args, mine), args)
    s, tabs = await fms_chat._open(s)
    try:
        found, jobs, counted = await _faults(s, tabs)
    except ToolInputError:
        raise
    except ValueError as e:  # no tab with stages, and why
        found, jobs, counted = [{"fault": str(e)}], 0, []
    if s["last_error"]:
        found.insert(0, {"fault": f"the last reading failed: {s['last_error']}"})
    can_fix = found and access.CURRENT.get().can("fms", access.EDIT)
    return {"system": s["name"], "tabs": counted, "jobs": jobs, "problems": found[:MAX_PROBLEMS],
            **({"more_problems": len(found) - MAX_PROBLEMS} if len(found) > MAX_PROBLEMS else {}),
            **({"next": NEXT} if can_fix else {})}


def _overview(mine: list[dict]) -> dict:
    systems = [s for s in fms_chat._systems(mine) if s["status"] == departments.ROLL_OUT]
    look = departments.to_check(store.rows("SELECT * FROM dept_systems ORDER BY added_at"))
    names, out = {d["id"]: d["name"] for d in mine}, []
    for s in systems:
        proposal = json.loads(s["proposal"]) if s["proposal"] and not s["layout"] else {}
        wrong = [x for x in (s["last_error"], proposal.get("error")) if x]
        if s["layout"] and s["unparsed"]:
            wrong.append(f"{s['unparsed']} Plan / Actual cells are not dates")
        wrong += look.get(s["id"], [])
        if wrong:
            out.append({"system": s["name"], "department": names[s["department_id"]], "problems": wrong})
    return {"systems": out, "systems_without_problems": len(systems) - len(out),
            "next": "The single cells of one system: fms_problems with its name."}


async def _faults(s: dict, tabs: list[str]) -> tuple[list[dict], int, list[str]]:
    """(faults, how many stage-jobs, the tabs that count) of one sheet, read now."""
    heads = await departments.HEADS(s, tabs, raw=True)
    counted = [t for t in departments.counted_tabs(s) if t in tabs]
    if not counted:
        counted = [p["tab"] for p in await departments._find_stages(s, tabs, s["name"]) if p["pick"]]
    found, read, jobs = [], {}, 0
    for tab in counted:
        grid = await departments.READER({**s, "tab": tab})
        try:
            layout = await asyncio.to_thread(fms_layout.detect, grid, title=tab)
        except ValueError as e:
            found.append({"tab": tab, "fault": str(e)})
            continue
        read[tab] = (layout, grid)
        jobs += len((await asyncio.to_thread(fms_layout.extract, grid, layout, s["name"], tab))[0])
        found += [{"tab": tab, **f} for f in await asyncio.to_thread(fms_faults.find, grid, layout, departments._today())]
    company = await departments._company_counts(s, tabs, heads)
    found += fms_faults.score(company, read, [t for t in counted if t in read])
    for tab in tabs:
        if fms_feeder.is_score(tab, heads.get(tab) or []):
            found += fms_faults.score_errors(tab, heads.get(tab) or [])
    return found, jobs, counted


# ---- fms_fix_preview ---------------------------------------------------------------------------------

PREVIEW_DESCRIPTION = (
    "Plan a correction in a system's Google Sheet, any tab (writes nothing): rows by their sheet row number, columns by their "
    "letter (as in fms_problems and fms_sheet_rows) or heading ('S1 - Call: Actual'). Put all changes for one tab in one call. "
    "'value' is what the cell gets (dates as YYYY-MM-DD, empty text clears it); 'same_as_row' copies the formula of another row, "
    "for a formula that is broken or was overwritten. Then give its plan_id to fms_fix_apply.")
PREVIEW_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["system", "changes"], "properties": {
    "system": fms_chat._SYSTEM, "sheet": fms_chat._SHEET,
    "tab": {"type": "string", "description": "The tab; empty = the system's FMS tab, when it has only one"},
    "changes": {"type": "array", "minItems": 1, "items": {
        "type": "object", "additionalProperties": False, "required": ["rows", "column"], "properties": {
            "rows": {"type": "array", "items": {"type": "integer", "minimum": 1}, "minItems": 1, "maxItems": MAX_ROWS,
                     "description": "Sheet row numbers, e.g. [7, 8]"},
            "column": {"type": "string", "description": "Column letter (D) or heading"},
            "value": {"type": "string", "description": "What each of these cells gets; or use same_as_row"},
            "same_as_row": {"type": "integer", "minimum": 1, "description": "Copy this row's formula of the column"}}}}}}


def _refused(source: str) -> str | None:
    """Why this person may not change a sheet of this kind; the same rules as for sheet changes outside FMS."""
    module, level, called = NEEDS[source]
    if not access.CURRENT.get().can(module, level):
        return f"Changing this sheet also needs {called}. Tell them to ask their admin."
    me = google_login.CURRENT_USER.get() or ""
    return sheet_edit.can_write(me) or (drive_edit.can_edit(me) if source == "mine" else None)


def _io(source: str) -> sheet_edit.SheetIO:
    return drive_edit.UserSheetIO(google_login.CURRENT_USER.get() or "") if source == "mine" else sheet_edit.IO


async def _get(io: sheet_edit.SheetIO, s: dict, ranges: list[str]) -> list[dict]:
    try:
        return (await io.get(s["spreadsheet_id"], ranges))["ranges"]
    except ToolInputError:
        raise
    except drive_edit.HttpError as e:
        if e.status in (403, 404) and not google_login.api_off_message(e.detail):
            raise ToolInputError(f"Your own Google login can't open the sheet of {s['name']}. Its owner has to share it with you as "
                                 "an editor; BSM AI does not change it with somebody else's login.") from e
        raise ToolInputError(f"The sheet of {s['name']} did not open: {drive_edit._explain(e)}") from e
    except Exception as e:  # noqa: BLE001 - tell the model the sheet did not open, not a stack trace
        raise ToolInputError(f"The sheet of {s['name']} did not open: {e}") from e


def _tab(s: dict, tabs: list[str], want: str) -> str:
    if want.strip():
        return fms_chat._find_tab(tabs, want)
    counted = departments.counted_tabs(s)
    if len(counted) != 1:
        raise ToolInputError(f"Say which tab of {s['name']}: {', '.join(counted or tabs)}")
    return counted[0]


class _Tab:
    """The headings of one tab: which column is meant, and which columns hold the dates of a stage."""

    def __init__(self, name: str, grid: list[list]):
        width = max((c + 1 for row in grid for c, v in enumerate(row) if fms_chat._text(v)), default=0)
        grid = [row[:width] for row in grid]
        self.name, self.header = name, fms_chat._header(grid)
        self.names = fms_chat._columns(grid, self.header)
        head = grid[self.header - 1] if self.header else []
        self.heads = [fms_chat._text(head[c]) if c < len(head) else "" for c in range(len(self.names))]
        try:
            layout = fms_layout.detect(grid, title=name)
        except ValueError:
            layout = {"stages": [], "key_cols": [0]}
        self.keys = layout["key_cols"]
        self.plans = {x["plan_col"] for x in layout["stages"]}
        self.actuals = {x["actual_col"] for x in layout["stages"]}

    def _with_letter(self, some) -> str:
        return ", ".join(f"{self.names[c]} ({fms_layout.column(c)})" for c in some)

    def column(self, want: str) -> int:
        hits = [c for c, n in enumerate(self.names) if norm(n) == norm(want)] or \
               [c for c, h in enumerate(self.heads) if h and norm(h) == norm(want)]
        if not hits and re.fullmatch(r"[A-Za-z]{1,3}", want) and (c := fms_feeder.index(want)) < len(self.names):
            hits = [c]
        if len(hits) == 1:
            return hits[0]
        if hits:
            raise ToolInputError(f"Several columns are called '{want}'. Say which: {self._with_letter(hits)}")
        named = [c for c, h in enumerate(self.heads) if h]
        raise ToolInputError(f"The tab {self.name} has no column '{want}'. Columns: {self._with_letter(named)}")


def _rows(change: dict) -> list[int]:
    try:
        rows = list(dict.fromkeys(int(r) for r in change.get("rows") or []))
    except (TypeError, ValueError) as e:
        raise ToolInputError("rows must be sheet row numbers") from e
    if not rows or min(rows) < 1:
        raise ToolInputError("Give the sheet row numbers in rows")
    return rows


def _written(value) -> str:
    """A date as year-month-day: 05/12/2026 is another day in a sheet that puts the month first."""
    text = str("" if value is None else value).strip()
    if (m := DAY.fullmatch(text)) and (day := fms_layout.parse_date(m[0].split()[0])):
        return day.isoformat() + (m[4] or "")
    return text


def _one_formula(formulas: list[list], row: int) -> int | None:
    """The row of the one formula that fills this whole column (ARRAYFORMULA), when it stands above `row`."""
    rows = [r + 1 for r in range(len(formulas)) if fms_chat._cell(formulas, r, 0).startswith("=")]
    return rows[0] if len(rows) == 1 and rows[0] < row and SPILLS.search(formulas[rows[0] - 1][0]) else None


def _doubts(at: str, c: int, row: int, before: dict, after: str, tab: _Tab, used: list[str], today: date) -> list[str]:
    """What the person should know before approving this cell."""
    if row == tab.header:
        return [f"{at} is a heading; formulas and people may look for its present text"]
    out = []
    if before["formula"] and not after.startswith("="):
        out.append(f"{at} has a formula; it would be replaced by a value")
    if after.startswith("=") or not after:
        return out
    if c in tab.plans | tab.actuals:
        day = fms_layout.parse_date(after)
        if not day:
            what = "the job stays pending" if c in tab.actuals else "the job is not counted"
            out.append(f"{at}: '{after}' is not a date, so {what}")
        elif c in tab.actuals and day > today:
            out.append(f"{at}: {day.day} {day:%b %Y} is in the future")
        return out
    words = [w for w in used if w and w != before["value"]] or [w for w in used if w]
    kinds = {norm(w): w for w in reversed(words)}
    if 0 < len(kinds) <= MAX_VOCABULARY and len(words) >= 2 * len(kinds) and norm(after) not in kinds:
        out.append(f"{at}: '{after}' is not used in this column yet. Used there: {', '.join(kinds.values())}")
    return out


async def fms_fix_preview(args: dict) -> dict:
    s = fms_chat._sheet_of(fms_chat._system(args, fms_chat._mine()), args)
    s, tabs = await fms_chat._open(s)
    source = s.get("source") or "shared"
    if no := _refused(source):
        raise ToolInputError(no)
    if sheet_edit.previews_left() < 1:
        raise ToolInputError(f"{sheet_edit.MAX_PREVIEWS} cards were made for this question; ask the user what to change")
    io, name = _io(source), _tab(s, tabs, str(args.get("tab") or ""))
    top = (await _get(io, s, [departments._area(name, f"A1:ZZ{departments.HEAD_ROWS}")]))[0]
    tab = _Tab(name, top.get("values") or [])

    wanted: dict[tuple[int, int], dict] = {}  # (row, column) -> the change
    for ch in args.get("changes") or []:
        rows, c = _rows(ch), tab.column(str(ch.get("column") or "").strip())
        if (ch.get("value") is None) == (ch.get("same_as_row") is None):
            raise ToolInputError("Each change needs either value or same_as_row")
        for r in rows:
            if (r, c) in wanted:
                raise ToolInputError(f"{fms_layout.column(c)}{r} is changed twice")
            if tab.header and r < tab.header:
                raise ToolInputError(f"Row {r} is above the heading row ({tab.header}); a person has to change that in the sheet")
            wanted[r, c] = ch
    if not wanted:
        raise ToolInputError("Say what to change: changes = [{rows, column, value}]")
    if len(wanted) > MAX_ROWS:
        raise ToolInputError(f"{len(wanted)} cells; at most {MAX_ROWS} at a time")

    some = sorted({c for _, c in wanted})
    # Whole columns: what else is written there, which formulas, and how far the tab goes.
    cols = dict(zip(some, await _get(io, s, [departments._area(name, f"{(x := fms_layout.column(c))}1:{x}") for c in some])))
    keys = await _get(io, s, [departments._area(name, f"{(x := fms_layout.column(c))}1:{x}") for c in tab.keys[:3]])
    today = departments._today()

    def at(grid: dict, kind: str, r: int) -> str:
        return fms_chat._cell(grid.get(kind) or [], r - 1, 0)
    cells, doubts = [], []
    for (r, c), ch in sorted(wanted.items()):
        x, col = fms_layout.column(c), cols[c]
        key = " | ".join(k for g in keys if (k := at(g, "values", r)))
        before = {"value": at(col, "values", r), "formula": f if (f := at(col, "formulas", r)).startswith("=") else ""}
        if not key and not before["value"] and not before["formula"] and r != tab.header:
            raise ToolInputError(f"Row {r} is empty")
        if whole := _one_formula(col.get("formulas") or [], r):
            raise ToolInputError(f"One formula in {x}{whole} fills the whole column {x}; a value typed into {x}{r} would break all of it. "
                                 "Correct the cells which that formula reads")
        if ch.get("value") is not None:
            after = _written(ch["value"])
        else:
            after = _copied(col, x, int(ch["same_as_row"]), r)
        if after == (before["formula"] or before["value"]):
            continue
        cells.append(asdict(Cell(departments._area(name, f"{x}{r}"), r, key, tab.names[c], before["value"], before["formula"], after)))
        used = [at(col, "values", i) for i in range(tab.header + 1, len(col.get("values") or []) + 1)]
        doubts += _doubts(f"{x}{r}", c, r, before, after, tab, used, today)
    if not cells:
        raise ToolInputError("Those cells already have these values; nothing to change")
    sheet_edit._run()["previews"] += 1
    plan_id = sheet_edit.save_plan({"id": s["spreadsheet_id"], "name": s["name"]}, name, cells, doubts,
                                   google_login.CURRENT_USER.get() or "", source)
    return {"status": "ready", "plan_id": plan_id, "system": s["name"], "tab": name, "rows": cells, "count": len(cells),
            "warnings": doubts, "next": "Give this plan_id to fms_fix_apply; the person approves it on the card."}


def _copied(col: dict, x: str, like: int, row: int) -> str:
    """The formula of row `like`, as it would read in `row`."""
    formula, value = (fms_chat._cell(col.get(kind) or [], like - 1, 0) for kind in ("formulas", "values"))
    if not formula.startswith("="):
        raise ToolInputError(f"Nothing to copy: in column {x}, " + (f"row {like} has only the value '{value}', no formula" if value
                                                                      else f"row {like} is empty"))
    if value.startswith("#"):
        raise ToolInputError(f"The formula in {x}{like} shows {value} itself; take a row where it works")
    try:
        return shifted(formula, row - like)
    except ValueError as e:
        raise ToolInputError(f"The formula of {x}{like} can't be copied to row {row}: {e}") from e


# ---- fms_fix_apply -----------------------------------------------------------------------------------

APPLY_DESCRIPTION = ("Write the plan of fms_fix_preview into the sheet. The person sees a card with every cell, before and after; it is "
                     "written only when they approve. The system's score is then counted again.")
APPLY_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["plan_id"], "properties": {"plan_id": {"type": "string"}}}
OTHER_DEPARTMENT = "That sheet belongs to another department, which this person may not change."


def _plan(plan_id: str) -> dict | None:
    """A plan of the person who asks."""
    p = sheet_edit._plan(plan_id)
    return p if p and p["user_email"] == (google_login.CURRENT_USER.get() or "") else None


def refused(args: dict) -> str | None:
    """Asked before the card and again before writing: access may have changed since."""
    p = _plan(str(args.get("plan_id") or ""))
    if not p:
        return None  # apply says that there is no such plan
    if departments.sheet_closed_to(access.CURRENT.get(), p["spreadsheet_id"]):
        return OTHER_DEPARTMENT
    return _refused(p["source"] or "shared")


card = sheet_edit.card


async def fms_fix_apply(args: dict) -> dict:
    plan_id = str(args.get("plan_id") or "")
    p = await asyncio.to_thread(_plan, plan_id)
    if not p:
        return {"status": "missing", "message": "Plan not found. Run fms_fix_preview first.", "steps": []}
    if no := await asyncio.to_thread(refused, args):
        return {"status": "not_allowed", "message": no, "steps": [no]}
    source = p["source"] or "shared"
    out = await sheet_edit.apply({"plan_id": plan_id}, _io(source), p["user_email"], source)
    if out["status"] in ("applied", "unknown"):
        for s in store.rows("SELECT id FROM dept_systems WHERE spreadsheet_id=%s", (p["spreadsheet_id"],)):
            task = asyncio.get_running_loop().create_task(departments.refresh_system(s["id"]))
            RUNNING.add(task)
            task.add_done_callback(RUNNING.discard)
    return out
