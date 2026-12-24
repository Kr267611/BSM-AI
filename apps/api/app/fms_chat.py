"""The FMS Bot's chat tools (Ask FMS in the FMS panel): systems, scores over any weeks, weak spots, how the score
works, every tab of a system's sheet, live rows with formulas, and reading a sheet again.

Everyone with the FMS module gets them, and every answer covers only the departments that person sees: the same
numbers as the FMS panel, never other departments. (The dept_ SQL tables stay for people with full company data.)
"""

import json
import re
from datetime import date

from . import access, departments, dept_score as ds, drive_edit, fms_layout, fms_lock, fms_tabs, fms_weak, mydrive, sheet_edit, store
from .errors import ToolInputError

MAX_JOBS = 100
MAX_ROWS = 30
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
STATES = {"juda": "Connected", "setup_baaki": "Setup pending", "sirf_link": "Link only",
          "layout_badla": "Layout changed", "sheet_nahi_khuli": "Sheet won't open", "login_gaya": "Sign in again",
          "band": "Not rolled out"}
FORMULA = "-(Pending + Late / 2) / Planned x 100"

_WEEKS = {"type": "integer", "minimum": 1, "maximum": departments.WEEKS_KEPT,
          "description": "How many full weeks, ending with 'week' (default 1)"}
_WEEK = {"type": "string", "description": "YYYY-MM-DD, any day of the last week wanted; empty = last full week"}
_SYSTEM = {"type": "string", "description": "System (sheet) name, e.g. Order FMS"}
_SHEET = {"type": "integer", "minimum": 1, "description": "Which linked sheet, if the system has several (default its own)"}


def offered(who: access.Person) -> bool:
    return who.can("fms")


# ---- helpers ---------------------------------------------------------------------------------

def _mine() -> list[dict]:
    who = access.CURRENT.get()
    mine = [d for d in departments.list_departments() if who.sees(d["id"])]
    if not mine:
        raise ToolInputError(access.NO_ACCESS)
    return mine


def _pick(items: list[dict], want: str, kind: str) -> dict:
    """One item by name: exact (case-blind) first, then the only one containing `want`."""
    w = want.strip().casefold()
    hits = [x for x in items if x["name"].casefold() == w] or [x for x in items if w and w in x["name"].casefold()]
    if len(hits) != 1:
        names = ", ".join(x["name"] for x in items) or "none"
        raise ToolInputError(f"Pick one {kind} this person may see: {names}")
    return hits[0]


def _systems(mine: list[dict]) -> list[dict]:
    ids = {d["id"] for d in mine}
    return [s for s in store.rows("SELECT * FROM dept_systems ORDER BY added_at") if s["department_id"] in ids]


def _system(args: dict, mine: list[dict]) -> dict:
    return _pick(_systems(mine), str(args.get("system") or ""), "system")


def _week(args: dict) -> str | None:
    week = str(args.get("week") or "").strip() or None
    if week:
        try:
            date.fromisoformat(week)
        except ValueError as e:
            raise ToolInputError("Give week as YYYY-MM-DD") from e
    return week


def _weeks(args: dict) -> int:
    try:
        weeks = int(args.get("weeks") or 1)
    except (TypeError, ValueError) as e:
        raise ToolInputError("weeks must be a number") from e
    if weeks not in departments.WEAK_WEEKS:
        raise ToolInputError(f"Pick 1 to {departments.WEEKS_KEPT} weeks")
    return weeks


def _stages(s: dict) -> list[dict]:
    return [{"name": st["name"], "doer": st.get("doer") or "(doer column)"} for _, layout in departments.counted(s)
            for st in layout["stages"]]


def _known_tabs(s: dict) -> list[str]:
    """The sheet's tabs as BSM AI last saw them (at setup, or when it looked for stages); no Google call."""
    if s["tabs"]:
        return json.loads(s["tabs"])
    return (json.loads(s["proposal"]) if s["proposal"] else {}).get("tabs") or []


# ---- fms_systems -------------------------------------------------------------------------------

SYSTEMS_DESCRIPTION = (
    "FMS systems (one Google Sheet each) of the departments this person may see: department, state (Connected, Setup "
    "pending, Sheet won't open, Sign in again: the person who connected it must, Layout changed, "
    "Not scored: its sheets can still be read, Link only, Not rolled out), "
    "sheet link and the tabs that count together, how many sheets are linked if more than one, HOD / PC / owner, last "
    "read and last error, stages with their doers, and the last accuracy check. 'query' filters by system, "
    "department or tab name, and adds each sheet's tabs.")
SYSTEMS_SCHEMA = {"type": "object", "additionalProperties": False, "properties": {
    "query": {"type": "string", "description": "Part of a system, department or tab name; empty = all"}}}


def fms_systems(args: dict) -> dict:
    mine = _mine()
    names = {d["id"]: d["name"] for d in mine}
    q = str(args.get("query") or "").strip().casefold()
    checks = departments.last_checks()
    out = []
    for s in _systems(mine):
        dept = names[s["department_id"]]
        tabs = _known_tabs(s)
        if q and not any(q in x.casefold() for x in (s["name"], dept, *tabs)):
            continue
        check, state, sheets = checks.get(s["id"]), departments._state(s), len(departments.linked_sheets(s))
        out.append({"name": s["name"], "department": dept,
                    "state": "Not scored" if state == "sirf_link" and sheets else STATES.get(state, "Unknown"),
                    "kind": s["kind"], "link": s["link"], "tab": ", ".join(departments.counted_tabs(s)), "hod": s.get("hod") or "",
                    "pc": s.get("pc") or "", "owner": s.get("owner") or "", "last_read_at": s["last_read_at"],
                    "last_error": s["last_error"], "stages": _stages(s),
                    "check": {k: check[k] for k in ("match", "at") if k in check} if check else None,
                    **({"sheets": sheets} if sheets > 1 else {}), **({"tabs": tabs} if q else {})})
    return {"systems": out, "count": len(out)}


# ---- fms_scores ---------------------------------------------------------------------------------

DESCRIPTION = (
    "FMS scores and jobs, the same numbers as the FMS panel, for the departments this person may see. "
    "show='summary' (default): the score of a department, a system or a doer over 'weeks' full weeks ending with 'week', "
    "with the score of each system, doer and stage inside it; with no department or system, every department. "
    "show='systems': every system side by side (or one department's): planned, done, late, pending, score, late_now, "
    "avg_delay (days, over the jobs behind their plan) and 'worst', its open job waiting longest; 'most_delayed' lists "
    "the systems with the longest waits, 'without_numbers' the systems that have no score and why. "
    "show='doers': every doer of all departments (or one) in one list, best score first, with avg_delay, 'worst' and "
    "weakest_system; default 4 weeks. Those in 'too_few_jobs' have too little work to be called good or weak. "
    "show='jobs': the single stage-jobs behind a number (filter system, doer, stage, late_only, week/weeks; row_no is the "
    f"row in the sheet's 'tab'). Score = {FORMULA}; 0 is best. at_week_close (one week only) is the score saved when that week ended.")
SCHEMA = {"type": "object", "additionalProperties": False, "properties": {
    "department": {"type": "string", "description": "Department name, e.g. Production"},
    "system": _SYSTEM,
    "doer": {"type": "string"},
    "stage": {"type": "string", "description": "jobs: one stage, e.g. S1 - CRR"},
    "show": {"type": "string", "enum": ["summary", "systems", "doers", "jobs"]},
    "week": _WEEK,
    "weeks": _WEEKS,
    "late_only": {"type": "boolean", "description": "jobs: only jobs that are late right now"}}}


def _at_close(week: str | None, weeks: int, dept_id: str, system_id: str = "", doer: str | None = None) -> dict | None:
    """The saved score of one week as it stood at week close; None for longer periods, or a doer inside one system."""
    if weeks != 1 or (system_id and doer):
        return None
    start = departments.period(1, week, departments._today())[1]
    return fms_lock.locked(start).get((dept_id, system_id, ds.normal_doer(doer or "")))


MAX_SYSTEMS = 60


def _side_by_side(mine: list[dict], week: str | None, weeks: int) -> dict:
    """departments.by_system for the bot: without ids, the weakest systems first."""
    def plain(row: dict | None) -> dict | None:
        return row and {k: plain(v) if k == "worst" else v for k, v in row.items() if k not in ("system_id", "department_id")}
    out = departments.by_system(weeks, week, {d["id"] for d in mine})
    waits = sorted((r for r in out["systems"] if r["worst"]), key=lambda r: -r["worst"]["days"])
    return {"weeks": weeks, "start": out["start"], "end": out["end"], "total": plain(out["total"]),
            "systems": [plain(r) for r in out["systems"][:MAX_SYSTEMS]], "systems_in_all": len(out["systems"]),
            "most_delayed": [{"system": r["system"], "department": r["department"], **r["worst"]} for r in waits[:10]],
            "without_numbers": [plain(r) for r in out["without"][:MAX_SYSTEMS]], "without_numbers_in_all": len(out["without"])}


MAX_DOERS = 20   # best, and as many weakest: each row costs money in every answer


def _doer_by_doer(mine: list[dict], week: str | None, weeks: int) -> dict:
    """departments.by_doer for the bot: short rows without ids; of a long list both ends."""
    out = departments.by_doer(weeks, week, {d["id"] for d in mine})

    def short(d: dict) -> dict:
        worst = d["worst"] and {k: d["worst"][k] for k in ("system", "stage", "days", "tab", "row_no")}
        return {**{k: d[k] for k in ("doer", "department", "planned", "done", "late", "pending", "score_pct", "grade", "late_now",
                                     "avg_delay")}, "worst": worst, "weakest_system": d["systems"][0]["system"]}
    rows = out["doers"]
    middle = max(0, len(rows) - 2 * MAX_DOERS)
    if middle:
        rows = rows[:MAX_DOERS] + rows[-MAX_DOERS:]
    return {"weeks": weeks, "start": out["start"], "end": out["end"], "min_jobs": out["min_jobs"], "doers": [short(d) for d in rows],
            "doers_in_all": len(out["doers"]), **({"left_out_in_the_middle": middle} if middle else {}),
            "too_few_jobs": [{k: d[k] for k in ("doer", "department", "planned", "late_now")} for d in out["few"][:MAX_DOERS]],
            "jobs_without_a_name": sum(out["no_name"].values())}


def fms_scores(args: dict) -> dict:
    mine = _mine()
    week, weeks = _week(args), _weeks(args)
    if args.get("show") in ("systems", "doers"):
        want = str(args.get("department") or "").strip()
        some = [_pick(mine, want, "department")] if want else mine
        if args["show"] == "systems":
            return _side_by_side(some, week, weeks)
        return _doer_by_doer(some, week, weeks if args.get("weeks") else 4)
    doer = str(args.get("doer") or "").strip() or None
    system = _system(args, mine) if str(args.get("system") or "").strip() else None
    want = str(args.get("department") or "").strip()
    if system:
        dept = next(d for d in mine if d["id"] == system["department_id"])
    elif want or args.get("show") == "jobs":
        dept = _pick(mine, want, "department") if want or len(mine) != 1 else mine[0]
    else:
        out = []
        for d in mine:
            p = departments.period_scores([d["id"]], weeks, week, doer=doer)
            row = {"department": d["name"], "grade": p["grade"], "late_now": p["late_now"], **p["score"]}
            closed = _at_close(week, weeks, d["id"], doer=doer)
            out.append({**row, "at_week_close": closed["score_pct"]} if closed else row)
        p = departments.period(weeks, week, departments._today())
        return {"weeks": weeks, "start": p[1].isoformat(), "end": p[2].isoformat(), "departments": out}
    try:
        if args.get("show") == "jobs":
            start = None
            if week or args.get("weeks"):
                start = departments.period(weeks, week, departments._today())[1]
            rows = departments.jobs(dept["id"], system["id"] if system else None, doer, start,
                                    bool(args.get("late_only")), weeks=weeks, stage=args.get("stage") or None)
            return {"department": dept["name"], "system": system["name"] if system else None, "jobs": len(rows),
                    "truncated": len(rows) > MAX_JOBS, "rows": rows[:MAX_JOBS]}
        p = departments.period_scores([dept["id"]], weeks, week, system_id=system["id"] if system else None, doer=doer)
    except ValueError as e:
        raise ToolInputError(str(e)) from e
    closed = _at_close(week, weeks, dept["id"], system["id"] if system else "", doer)
    return {"department": dept["name"], "system": system["name"] if system else None, "doer": doer, **p,
            **({"at_week_close": closed} if closed else {})}


# ---- fms_weak_spots --------------------------------------------------------------------------------

WEAK_DESCRIPTION = (
    "The FMS panel's Weak spots for the departments this person may see, over 'weeks' full weeks (default 4): weakest "
    "systems (with their weakest stage and jobs late now), weakest doers in each system, weakest and best doers overall, "
    "and per department its weakest and best doers. Doers with fewer than min_jobs planned jobs (default 5) are left out. "
    "Asked who is weak in one system: give 'system'; then you get that system's doers, weakest first, its stages, and "
    "apart from them the doers with too few jobs to judge.")
WEAK_SCHEMA = {"type": "object", "additionalProperties": False, "properties": {
    "weeks": {**_WEEKS, "description": "How many full weeks (default 4)"}, "week": _WEEK,
    "department": {"type": "string", "description": "Only this department"},
    "system": {**_SYSTEM, "description": "Only this system: its weak doers and stages"},
    "min_jobs": {"type": "integer", "minimum": 1, "description": "Least planned jobs for a doer to be listed (default 5)"}}}
TOP = 10


def _best(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda r: (-r["score_pct"], -r["planned"]))


def _weak_in(system: dict, dept: dict, weeks: int, week: str | None, min_jobs: int) -> dict:
    """One system's doers, weakest first. Those with fewer than min_jobs are listed apart: one late job would make them "weak"."""
    p = departments.period_scores([dept["id"]], weeks, week, system_id=system["id"])
    return {"system": system["name"], "department": dept["name"], "weeks": weeks, "start": p["start"], "end": p["end"],
            "min_jobs": min_jobs, "score": p["score"], "grade": p["grade"], "late_now": p["late_now"],
            "weakest_doers": [d for d in p["doers"] if d["planned"] >= min_jobs],
            "too_few_jobs": [{"doer": d["doer"], "planned": d["planned"]} for d in p["doers"] if d["planned"] < min_jobs],
            "stages": p["stages"]}


def fms_weak_spots(args: dict) -> dict:
    mine = _mine()
    if str(args.get("department") or "").strip():
        mine = [_pick(mine, str(args["department"]), "department")]
    weeks = _weeks({"weeks": args.get("weeks") or 4})
    try:
        min_jobs = max(1, int(args.get("min_jobs") or fms_weak.MIN_JOBS))
        if str(args.get("system") or "").strip():
            system = _system(args, mine)
            return _weak_in(system, next(d for d in mine if d["id"] == system["department_id"]), weeks, _week(args), min_jobs)
        w = departments.weak_spots(weeks, _week(args), {d["id"] for d in mine}, min_jobs=min_jobs)
    except ValueError as e:
        raise ToolInputError(str(e)) from e
    drop = ("department_id", "system_id")
    clean = [{k: v for k, v in d.items() if k not in drop} for d in w["doers"]]
    return {"weeks": weeks, "start": w["start"], "end": w["end"], "min_jobs": w["min_jobs"],
            "systems": [{k: v for k, v in s.items() if k not in drop} for s in w["systems"]][:TOP],
            "weakest_in_systems": [{k: v for k, v in s.items() if k not in drop} for s in w["system_doers"]][:TOP],
            "weakest_doers": clean[:TOP], "best_doers": _best(clean)[:TOP],
            "departments": [{"department": d["name"],
                             "weakest": [x for x in clean if x["department"] == d["name"]][:3],
                             "best": _best([x for x in clean if x["department"] == d["name"]])[:3]} for d in mine],
            "doers_left_out": w["few"]}


# ---- fms_scoring -----------------------------------------------------------------------------------

SCORING_DESCRIPTION = (
    "How the FMS score works: the formula, what a stage-job, Late and Pending are, the colour limits and week start from "
    "the FMS settings, and the 5-job rule of the doer lists. With 'system': also that system's own skill (its stages, "
    "doers, columns and Rules tab), written from its sheet.")
SCORING_SCHEMA = {"type": "object", "additionalProperties": False, "properties": {"system": _SYSTEM}}


def fms_scoring(args: dict) -> dict:
    mine = _mine()
    s = departments.get_settings()
    out = {
        "formula": f"Score = {FORMULA}, rounded to 2 places like the sheets; 0 is best, -100 is nothing done.",
        "stage_job": "Each stage of each sheet row with a Plan date is one stage-job, counted in the week of its Plan date.",
        "planned": "Stage-jobs whose Plan date is in the period.",
        "done_on_time": "Actual date on or before the Plan date.",
        "late": "Done, but the Actual date is after the Plan date (counts half).",
        "pending": "No Actual date yet (counts fully, even before the Plan date has passed).",
        "late_now": "Open stage-jobs whose Plan date is before today, whatever their week.",
        "several_weeks": "Over several weeks all stage-jobs are pooled into one score; weekly scores are never averaged.",
        "settings": {"week_starts": DAYS[int(s["week_start"])], "yellow_below": s["yellow"], "red_below": s["red"],
                     "grades": f"Good: score >= {s['yellow']}; Watch: >= {s['red']}; Poor: below {s['red']}"},
        "min_jobs_for_doer_lists": fms_weak.MIN_JOBS,
        "sheets_read": "Each Connected system's sheet is read again every few hours and by the Refresh button.",
    }
    if str(args.get("system") or "").strip():
        sysrow = _system(args, mine)
        skill = store.get_skill(departments.skill_id(sysrow["id"]))
        out["system"] = {"name": sysrow["name"], "stages": _stages(sysrow),
                         "skill": (skill or {}).get("content") or "No skill yet: the system is not set up."}
    return out


# ---- fms_sheet_tab ---------------------------------------------------------------------------------

MAX_TAB_ROWS = 40
MAX_CHARS = 9_000        # rows of one answer; the rest is reached with find, column or totals
MAX_CELL = 200
MAX_HEADINGS = 20
# What formulas and checkboxes filled down to the last row leave in rows nobody has used yet.
UNUSED = {"", "false", "0", "0.0", "0.00", "-", "–", "#n/a", "#ref!", "#value!", "#name?", "#div/0!", "#error!"}

TAB_DESCRIPTION = (
    "Any tab of a system's Google Sheet, read live; also of a system that is not scored or not set up. Without 'tab': every tab with "
    f"its headings. With 'tab': its headings, how many rows are filled, and up to {MAX_TAB_ROWS} rows (the first; last=true "
    "for the newest at the bottom). 'find' keeps rows with a text in any cell; 'column' + 'value' rows with it in that "
    "column. For any total or count use sum_columns / group_by: exact, worked out over all kept rows. Never add up rows "
    "yourself. Formulas: fms_sheet_rows.")
TAB_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["system"], "properties": {
    "system": _SYSTEM, "sheet": _SHEET,
    "tab": {"type": "string", "description": "Tab name, or part of it; empty = list the tabs"},
    "find": {"type": "string", "description": "Only rows with this text in any cell"},
    "column": {"type": "string", "description": "With 'value': the column to look in, exactly as in 'columns'"},
    "value": {"type": "string"},
    "sum_columns": {"type": "array", "items": {"type": "string"}, "maxItems": 5,
                    "description": "Columns to add up, exactly as in 'columns'"},
    "group_by": {"type": "string", "description": "One total and row count per value of this column"},
    "limit": {"type": "integer", "minimum": 1, "maximum": MAX_TAB_ROWS, "description": "Rows to show (default 20)"},
    "last": {"type": "boolean", "description": "Show the last rows instead of the first"},
    "header_row": {"type": "integer", "minimum": 1, "description": "Only if the headings came out wrong: their sheet row"}}}


def _sheet_of(s: dict, args: dict) -> dict:
    """The system with the sheet to read: its own, else the first one linked to it, or the linked sheet number `sheet`
    (as in the panel's Links column). "which": "2 of 3" when several are linked."""
    linked = departments.linked_sheets(s)
    try:
        n = int(args.get("sheet") or 0)
    except (TypeError, ValueError) as e:
        raise ToolInputError("sheet must be a number") from e
    if n and not 1 <= n <= len(linked):
        raise ToolInputError(f"{s['name']} has {len(linked)} linked sheets.")
    sheet = linked[n - 1] if n else s["spreadsheet_id"] or (linked[0] if linked else "")
    if not sheet:
        raise ToolInputError(f"{s['name']} has no Google Sheet, only a link.")
    if departments.sheet_closed_to(access.CURRENT.get(), sheet):
        raise ToolInputError("That sheet belongs to another department, which this person may not see.")
    which = f"{linked.index(sheet) + 1} of {len(linked)}" if len(linked) > 1 and sheet in linked else ""
    if sheet == s["spreadsheet_id"]:
        return {**s, "which": which, "own": True}
    return {**s, "which": which, "own": False, "spreadsheet_id": sheet, "source": "shared", "tab": "", "layout": ""}


async def _open(s: dict) -> tuple[dict, list[str]]:
    try:
        # A sheet that is only linked was never given to BSM AI: the admin's own login reads it for people with all departments.
        return await departments.open_system(s, s["own"] or access.CURRENT.get().all_departments)
    except ValueError as e:
        raise ToolInputError(f"The sheet of {s['name']} did not open: {str(e).removeprefix('The sheet did not open. ')}") from e


def _find_tab(tabs: list[str], want: str) -> str:
    try:
        return departments.find_tab(tabs, want)
    except ValueError as e:
        raise ToolInputError(str(e)) from e


def _text(v) -> str:
    return " ".join(str("" if v is None else v).split())


def _is_word(cell: str) -> bool:
    return bool(cell) and mydrive._number(cell) is None and fms_layout.parse_date(cell) is None


def _header(grid: list[list]) -> int:
    """The sheet row of a tab's headings: the stage headings, else the first well-filled row of words near the top.
    0 when the tab is not a table (notes, instructions)."""
    try:
        return fms_layout.detect(grid)["header_row"]
    except ValueError:
        pass
    top = [[_text(c) for c in r] for r in grid[:departments.HEAD_ROWS]]
    widest = max((sum(1 for c in r if c) for r in top), default=0)
    for i, r in enumerate(top[:15]):
        filled = sum(1 for c in r if c)
        if filled >= max(2, 0.6 * widest) and sum(1 for c in r if _is_word(c)) > filled / 2:
            return i + 1
    return 0


def _columns(grid: list[list], header: int) -> list[str]:
    """One name per column, never the same twice: the heading; a repeated one ("Plan") with its stage or column letter."""
    head = [_text(c) for c in grid[header - 1]] if 0 < header <= len(grid) else []
    width = max([len(head), *(len(r) for r in grid[header:])])
    head += [""] * (width - len(head))
    try:
        layout = fms_layout.detect(grid)
        stages = layout["stages"] if layout["header_row"] == header else []
    except ValueError:
        stages = []
    out: list[str] = []
    for c, h in enumerate(head):
        name = h or f"Column {_col(c)}"
        if h and head.count(h) > 1:
            stage = next((s["name"] for s in reversed(stages) if s["plan_col"] <= c), "")
            name = f"{stage}: {h}" if stage else f"{h} ({_col(c)})"
        out.append(name if name not in out else f"{name} ({_col(c)})")
    return out


async def fms_sheet_tab(args: dict) -> dict:
    s = _sheet_of(_system(args, _mine()), args)
    probe, tabs = await _open(s)
    fms_tab = (", ".join(departments.counted_tabs(s)) or (tabs[0] if tabs else "")) if s["layout"] else ""
    base = {"system": s["name"], "fms_tab": fms_tab, **({"sheet": s["which"]} if s["which"] else {})}
    try:
        if not str(args.get("tab") or "").strip():
            return {**base, "tabs": _tab_list(tabs, await departments.HEADS(probe, tabs) if tabs else {})}
        tab = _find_tab(tabs, str(args["tab"]))
        grid = await departments.SHOWN({**probe, "tab": tab})
    except ToolInputError:
        raise
    except Exception as e:  # noqa: BLE001 - tell the model the tab was not read, not a stack trace
        raise ToolInputError(f"The sheet of {s['name']} could not be read: {e}") from e
    return {**base, "tab": tab, **_tab_view(tab, grid, args)}


def _tab_list(tabs: list[str], heads: dict[str, list[list]]) -> list[dict]:
    stages = {g["tab"]: g["stages"] for g in departments.stage_tabs(tabs, heads)[0]}
    out = []
    for t in tabs:
        grid = heads.get(t) or []
        header = _header(grid)
        names = list(dict.fromkeys(h[:MAX_CELL // 4] for h in map(_text, grid[header - 1]) if h)) if header else []
        out.append({"tab": t, "header_row": header, "headings": names[:MAX_HEADINGS],
                    **({"more_headings": len(names) - MAX_HEADINGS} if len(names) > MAX_HEADINGS else {}),
                    **({"stages": stages[t]} if t in stages else {})})
    return out


def _tab_view(tab: str, grid: list[list], args: dict) -> dict:
    header = int(args.get("header_row") or 0) or _header(grid)
    names = _columns(grid, header)
    rows = [(i, [_text(c) for c in r] + [""] * (len(names) - len(r))) for i, r in enumerate(grid[header:], header + 1)]
    serial = {c for c, n in enumerate(names) if re.sub(r"[^a-z]", "", n.lower()) in fms_tabs.SERIAL}  # a serial number alone does not fill a row
    rows = [(i, r) for i, r in rows if any(v.casefold() not in UNUSED for c, v in enumerate(r) if c not in serial)]
    out = {"header_row": header, "rows_filled": len(rows)}
    if fms_layout.month_first(c for _, r in rows for c in r):
        out["dates"] = "This tab writes the month first: 12/24/2026 is 24 December. Give dates day first in the answer."
    find, value = _text(args.get("find")).casefold(), _text(args.get("value")).casefold()
    if find:
        rows = [(i, r) for i, r in rows if any(find in c.casefold() for c in r)]
    if str(args.get("column") or "").strip():
        c = mydrive._col(names, args["column"])
        rows = [(i, r) for i, r in rows if (value in r[c].casefold() if value else not r[c])]
    if find or args.get("column"):
        out["rows_found"] = len(rows)
    if args.get("sum_columns") or args.get("group_by"):
        got = mydrive.total(tab, names, [r for _, r in rows], {k: args.get(k) for k in ("sum_columns", "group_by")})
        return {**out, "totals": {k: got[k] for k in ("group_by", "groups", "group_count", "grand_total", "note") if got[k]}}
    try:
        limit = max(1, min(int(args.get("limit") or 20), MAX_TAB_ROWS))
    except (TypeError, ValueError) as e:
        raise ToolInputError("limit must be a number") from e
    used = [c for c in range(len(names)) if not names[c].startswith("Column ") or any(r[c] for _, r in rows)]
    newest = bool(args.get("last"))
    shown, size = [], 0
    for i, r in (reversed(rows[-limit:]) if newest else rows[:limit]):
        one = {"row": i, "cells": [r[c][:MAX_CELL] for c in used]}
        size += len(json.dumps(one, ensure_ascii=False))
        if shown and size > MAX_CHARS:
            break
        shown.append(one)
    out.update(columns=[names[c] for c in used], rows=shown[::-1] if newest else shown, truncated=len(shown) < len(rows))
    if out["truncated"]:
        out["note"] = (f"{len(shown)} of {len(rows)} rows shown. Narrow with find or column, see the newest with last=true, "
                       "and take totals from sum_columns / group_by.")
    return out


# ---- fms_sheet_rows --------------------------------------------------------------------------------

ROWS_DESCRIPTION = (
    f"Live rows of a system's Google Sheet (up to {MAX_ROWS}): every column's header and stage label, and each cell's "
    "value and formula (when it has one). Use it to show what is in a row or which formula sits in which column. Row "
    "numbers are sheet rows (row_no in fms_scores jobs, 'row' in fms_sheet_tab).")
ROWS_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["system", "rows"], "properties": {
    "system": _SYSTEM,
    "sheet": _SHEET, "tab": {"type": "string", "description": "The tab the row is in; empty = the system's FMS tab, when it has only one"},
    "rows": {"type": "array", "items": {"type": "integer", "minimum": 1}, "maxItems": MAX_ROWS,
             "description": "Sheet row numbers, e.g. [7, 8]"}}}


def sheet_io(system: dict):
    """The shared folder's sheets, or a sheet from the Drive of the admin who added it."""
    if system.get("source") == "mine":
        return drive_edit.UserSheetIO(system.get("added_by") or "")
    return sheet_edit.IO


_col = fms_layout.column


def _cell(grid: list, r: int, c: int) -> str:
    row = grid[r] if r < len(grid) else []
    return str(row[c]) if c < len(row) and row[c] is not None else ""


async def fms_sheet_rows(args: dict) -> dict:
    s = _sheet_of(_system(args, _mine()), args)
    if str(args.get("tab") or "").strip():
        s, tabs = await _open(s)
        s = {**s, "tab": _find_tab(tabs, str(args["tab"]))}
        header = _header((await departments.HEADS(s, [s["tab"]]))[s["tab"]])
    elif len(several := departments.counted_tabs(s)) > 1:
        raise ToolInputError(f"{s['name']} counts several tabs: {', '.join(several)}. Say which one the row is in ('tab' in fms_scores jobs).")
    elif s["layout"]:
        header = int(json.loads(s["layout"])["header_row"])
    else:
        raise ToolInputError(f"{s['name']} is not set up yet: say which tab (fms_sheet_tab lists them).")
    try:
        want = sorted({int(r) for r in args.get("rows") or []})
    except (TypeError, ValueError) as e:
        raise ToolInputError("rows must be sheet row numbers") from e
    if not want or len(want) > MAX_ROWS or want[0] <= header:
        raise ToolInputError(f"Give 1 to {MAX_ROWS} row numbers below the header row ({header}).")
    tab = "'" + s["tab"].replace("'", "''") + "'!" if s["tab"] else ""
    ranges = [f"{tab}{max(1, header - 1)}:{max(1, header)}", *(f"{tab}{r}:{r}" for r in want)]
    try:
        got = (await sheet_io(s).get(s["spreadsheet_id"], ranges))["ranges"]
    except ToolInputError:
        raise
    except Exception as e:  # noqa: BLE001 - tell the model the sheet did not open, not a stack trace
        raise ToolInputError(f"The sheet of {s['name']} did not open: {e}") from e
    top = (got[0].get("values") or []) if header else []
    labels, heads = (top[0] if len(top) > 1 else []), (top[-1] if top else [])
    width = max([len(labels), len(heads), *(len((g.get("values") or [[]])[0]) for g in got[1:] if g.get("values"))])
    columns, above = [], ""
    for c in range(width):
        above = _cell([labels], 0, c) or above
        if _cell([heads], 0, c) or above:
            columns.append({"col": _col(c), "header": _cell([heads], 0, c), "above": above})
    rows = []
    for r, g in zip(want, got[1:]):
        values, formulas = g.get("values") or [], g.get("formulas") or []
        cells = []
        for c in range(max(len(values[0]) if values else 0, len(formulas[0]) if formulas else 0)):
            v, f = _cell(values, 0, c), _cell(formulas, 0, c)
            if not v and not f:
                continue
            cell = {"col": _col(c), "header": _cell([heads], 0, c), "value": v}
            if f.startswith("="):
                cell["formula"] = f
            cells.append(cell)
        rows.append({"row": r, "cells": cells})
    return {"system": s["name"], "tab": s["tab"], "header_row": header, "columns": columns, "rows": rows}


# ---- fms_refresh -----------------------------------------------------------------------------------

REFRESH_DESCRIPTION = ("Read a system's Google Sheet again now and recount its scores (like the panel's Refresh). "
                       "Writes nothing to the sheet.")
REFRESH_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["system"],
                  "properties": {"system": _SYSTEM}}


async def fms_refresh(args: dict) -> dict:
    s = _system(args, _mine())
    return {"system": s["name"], **await departments.refresh_system(s["id"])}
