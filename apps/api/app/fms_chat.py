"""FMS questions in chat for someone who sees only some departments (or has FMS without company data).

They get no SQL on the FMS tables, because the text of a query can't be limited safely to some departments. This tool
gives the same numbers as the FMS page, for their departments only.
"""

from datetime import date

from . import access, departments
from .errors import ToolInputError

MAX_JOBS = 100
DESCRIPTION = (
    "FMS scores and jobs of the departments this person may see (their FMS access is limited, so there is no SQL on "
    "dept_ tables). show='summary': a department's weekly score, doers and systems; without 'department' a short list of "
    "all their departments. show='jobs': the single jobs (filter by doer, week, late_only). week = any date in that week "
    "(YYYY-MM-DD); empty = last full week. Score = -(Pending + Late / 2) / Planned x 100; 0 is best.")
SCHEMA = {"type": "object", "additionalProperties": False, "properties": {
    "department": {"type": "string", "description": "Department name, e.g. Production"},
    "show": {"type": "string", "enum": ["summary", "jobs"]},
    "week": {"type": "string", "description": "YYYY-MM-DD, any day of the week"},
    "doer": {"type": "string"},
    "late_only": {"type": "boolean", "description": "jobs: only jobs that are late right now"}}}


def offered(who: access.Person) -> bool:
    return who.can("fms") and access.sql_level(who) != "full"


def fms_scores(args: dict) -> dict:
    who = access.CURRENT.get()
    mine = [d for d in departments.list_departments() if who.sees(d["id"])]
    if not mine:
        raise ToolInputError(access.NO_ACCESS)
    names = ", ".join(d["name"] for d in mine)
    week = str(args.get("week") or "").strip() or None
    if week:
        try:
            date.fromisoformat(week)
        except ValueError as e:
            raise ToolInputError("Give week as YYYY-MM-DD") from e
    want = str(args.get("department") or "").strip().lower()
    if not want and args.get("show") != "jobs":
        o = departments.overview(week, only={d["id"] for d in mine})
        return {"week": o["week"], "departments": [{"department": c["name"], "grade": c["grade"], "late_now": c["late_now"],
                                                    **c["score"]} for c in o["departments"]]}
    chosen = [d for d in mine if d["name"].lower() == want] or [d for d in mine if want and want in d["name"].lower()]
    if len(chosen) != 1 and len(mine) == 1 and not want:
        chosen = mine
    if len(chosen) != 1:
        raise ToolInputError(f"Pick one department this person may see: {names}")
    dept = chosen[0]
    if args.get("show") == "jobs":
        start = departments.week_of(week) if week else None
        rows = departments.jobs(dept["id"], doer=args.get("doer") or None, week=start, late=bool(args.get("late_only")))
        return {"department": dept["name"], "jobs": len(rows), "truncated": len(rows) > MAX_JOBS, "rows": rows[:MAX_JOBS]}
    d = departments.department_detail(dept["id"], week)
    doer = str(args.get("doer") or "").strip().lower()
    return {"department": d["name"], "week": d["week"], "score": d["score"], "grade": d["grade"], "late_now": d["late_now"],
            "doers": [x for x in d["doers"] if doer in x["doer"].lower()],
            "systems": [{k: s[k] for k in ("name", "kind", "score", "grade", "late_now")} for s in d["systems"]]}
