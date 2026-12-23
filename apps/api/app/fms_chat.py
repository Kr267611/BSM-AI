"""The FMS Bot's chat tools (Ask FMS in the FMS panel): systems, scores over any weeks, weak spots, how the score
works, a sheet's live rows with formulas, and reading a sheet again.

Everyone with the FMS module gets them, and every answer covers only the departments that person sees: the same
numbers as the FMS panel, never other departments. (The dept_ SQL tables stay for people with full company data.)
"""

import json
from datetime import date

from . import access, departments, dept_score as ds, drive_edit, fms_lock, fms_weak, sheet_edit, store
from .errors import ToolInputError

MAX_JOBS = 100
MAX_ROWS = 30
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
STATES = {"juda": "Connected", "setup_baaki": "Setup pending", "sirf_link": "Link only",
          "layout_badla": "Layout changed", "sheet_nahi_khuli": "Sheet won't open", "band": "Not rolled out"}
FORMULA = "-(Pending + Late / 2) / Planned x 100"

_WEEKS = {"type": "integer", "minimum": 1, "maximum": departments.WEEKS_KEPT,
          "description": "How many full weeks, ending with 'week' (default 1)"}
_WEEK = {"type": "string", "description": "YYYY-MM-DD, any day of the last week wanted; empty = last full week"}
_SYSTEM = {"type": "string", "description": "System (sheet) name, e.g. Order FMS"}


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
    layout = json.loads(s["layout"]) if s["layout"] else {}
    return [{"name": st["name"], "doer": st.get("doer") or "(doer column)"} for st in layout.get("stages", [])]


# ---- fms_systems -------------------------------------------------------------------------------

SYSTEMS_DESCRIPTION = (
    "FMS systems (one Google Sheet each) of the departments this person may see: department, state (Connected, Setup "
    "pending, Sheet won't open, Layout changed, Link only, Not rolled out), sheet link and tab, HOD / PC / owner, last "
    "read and last error, stages with their doers, and the last accuracy check. 'query' filters by system or department name.")
SYSTEMS_SCHEMA = {"type": "object", "additionalProperties": False, "properties": {
    "query": {"type": "string", "description": "Part of a system or department name; empty = all"}}}


def fms_systems(args: dict) -> dict:
    mine = _mine()
    names = {d["id"]: d["name"] for d in mine}
    q = str(args.get("query") or "").strip().casefold()
    checks = departments.last_checks()
    out = []
    for s in _systems(mine):
        dept = names[s["department_id"]]
        if q and q not in s["name"].casefold() and q not in dept.casefold():
            continue
        check = checks.get(s["id"])
        out.append({"name": s["name"], "department": dept, "state": STATES.get(departments._state(s), "Unknown"),
                    "kind": s["kind"], "link": s["link"], "tab": s["tab"], "hod": s.get("hod") or "",
                    "pc": s.get("pc") or "", "owner": s.get("owner") or "", "last_read_at": s["last_read_at"],
                    "last_error": s["last_error"], "stages": _stages(s),
                    "check": {k: check[k] for k in ("match", "at") if k in check} if check else None})
    return {"systems": out, "count": len(out)}


# ---- fms_scores ---------------------------------------------------------------------------------

DESCRIPTION = (
    "FMS scores and jobs, the same numbers as the FMS panel, for the departments this person may see. "
    "show='summary' (default): the score of a department, a system or a doer over 'weeks' full weeks ending with 'week', "
    "with the score of each system, doer and stage inside it; with no department or system, every department. "
    "show='jobs': the single stage-jobs behind a number (filter system, doer, stage, late_only, week/weeks; row_no is the "
    f"sheet row). Score = {FORMULA}; 0 is best. at_week_close (one week only) is the score saved when that week ended.")
SCHEMA = {"type": "object", "additionalProperties": False, "properties": {
    "department": {"type": "string", "description": "Department name, e.g. Production"},
    "system": _SYSTEM,
    "doer": {"type": "string"},
    "stage": {"type": "string", "description": "jobs: one stage, e.g. S1 - CRR"},
    "show": {"type": "string", "enum": ["summary", "jobs"]},
    "week": _WEEK,
    "weeks": _WEEKS,
    "late_only": {"type": "boolean", "description": "jobs: only jobs that are late right now"}}}


def _at_close(week: str | None, weeks: int, dept_id: str, system_id: str = "", doer: str | None = None) -> dict | None:
    """The saved score of one week as it stood at week close; None for longer periods, or a doer inside one system."""
    if weeks != 1 or (system_id and doer):
        return None
    start = departments.period(1, week, departments._today())[1]
    return fms_lock.locked(start).get((dept_id, system_id, ds.normal_doer(doer or "")))


def fms_scores(args: dict) -> dict:
    mine = _mine()
    week, weeks = _week(args), _weeks(args)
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
    "and per department its weakest and best doers. Doers with fewer than min_jobs planned jobs (default 5) are left out.")
WEAK_SCHEMA = {"type": "object", "additionalProperties": False, "properties": {
    "weeks": {**_WEEKS, "description": "How many full weeks (default 4)"}, "week": _WEEK,
    "department": {"type": "string", "description": "Only this department"},
    "min_jobs": {"type": "integer", "minimum": 1, "description": "Least planned jobs for a doer to be listed (default 5)"}}}
TOP = 10


def _best(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda r: (-r["score_pct"], -r["planned"]))


def fms_weak_spots(args: dict) -> dict:
    mine = _mine()
    if str(args.get("department") or "").strip():
        mine = [_pick(mine, str(args["department"]), "department")]
    weeks = _weeks({"weeks": args.get("weeks") or 4})
    try:
        w = departments.weak_spots(weeks, _week(args), {d["id"] for d in mine},
                                   min_jobs=max(1, int(args.get("min_jobs") or fms_weak.MIN_JOBS)))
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


# ---- fms_sheet_rows --------------------------------------------------------------------------------

ROWS_DESCRIPTION = (
    f"Live rows of a system's Google Sheet (up to {MAX_ROWS}): every column's header and stage label, and each cell's "
    "value and formula (when it has one). Use it to show what is in a row or which formula sits in which column. Row "
    "numbers are sheet rows (row_no in fms_scores jobs).")
ROWS_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["system", "rows"], "properties": {
    "system": _SYSTEM,
    "rows": {"type": "array", "items": {"type": "integer", "minimum": 1}, "maxItems": MAX_ROWS,
             "description": "Sheet row numbers, e.g. [7, 8]"}}}


def sheet_io(system: dict):
    """The shared folder's sheets, or a sheet from the Drive of the admin who added it."""
    if system.get("source") == "mine":
        return drive_edit.UserSheetIO(system.get("added_by") or "")
    return sheet_edit.IO


def _col(i: int) -> str:
    out = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        out = chr(65 + r) + out
    return out


def _cell(grid: list, r: int, c: int) -> str:
    row = grid[r] if r < len(grid) else []
    return str(row[c]) if c < len(row) and row[c] is not None else ""


async def fms_sheet_rows(args: dict) -> dict:
    mine = _mine()
    s = _system(args, mine)
    if not s["spreadsheet_id"] or not s["layout"]:
        raise ToolInputError(f"{s['name']} is not set up yet, so its sheet rows can't be read.")
    header = int(json.loads(s["layout"])["header_row"])
    try:
        want = sorted({int(r) for r in args.get("rows") or []})
    except (TypeError, ValueError) as e:
        raise ToolInputError("rows must be sheet row numbers") from e
    if not want or len(want) > MAX_ROWS or want[0] <= header:
        raise ToolInputError(f"Give 1 to {MAX_ROWS} row numbers below the header row ({header}).")
    tab = f"'{s['tab']}'!" if s["tab"] else ""
    ranges = [f"{tab}{max(1, header - 1)}:{header}", *(f"{tab}{r}:{r}" for r in want)]
    try:
        got = (await sheet_io(s).get(s["spreadsheet_id"], ranges))["ranges"]
    except ToolInputError:
        raise
    except Exception as e:  # noqa: BLE001 - tell the model the sheet did not open, not a stack trace
        raise ToolInputError(f"The sheet of {s['name']} did not open: {e}") from e
    top = got[0].get("values") or []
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
