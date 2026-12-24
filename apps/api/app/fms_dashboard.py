"""The FMS dashboard (`/fms`, first tab): one answer with everything that is and is not happening in the systems.

Every number is the other tabs' number: the same jobs (departments._stage_pairs) and the same maths (fms_weak, dept_score).
"""

from collections import Counter
from datetime import date, timedelta

from . import db, departments as dp, dept_score as ds, fms_weak

TREND_WEEKS = 8
QUIET_DAYS = 14   # a connected system in which nothing was marked done for this long
TOP = 5           # rows in each short list
MAX_JOBS = 300    # jobs behind a count
NO_PERSON = ("juda", "sirf_link", "band")  # states that wait for nobody


def _names(only: set[str] | None) -> dict[str, str]:
    return {d["id"]: d["name"] for d in dp.list_departments() if only is None or d["id"] in only}


def _history(dept_ids: list[str], start: date, end: date) -> list[dict]:
    """Planned / done / on time per system and week from `start`: up to 16 weeks, so counted in the database."""
    return db.rows("SELECT department_id, system_id, (plan_date - %s::date) / 7 AS week, count(*) AS planned, count(actual_date) AS done, "
                   "count(*) FILTER (WHERE actual_date <= plan_date) AS on_time FROM warehouse.dept_stage_jobs "
                   "WHERE department_id = ANY(%s) AND plan_date BETWEEN %s AND %s GROUP BY 1, 2, 3", (start, dept_ids, start, end))


def _pooled(rows: list[dict]) -> dict:
    planned, done, on_time = (sum(r[k] for r in rows) for k in ("planned", "done", "on_time"))
    return {"planned": planned, "done": done, "late": done - on_time, "pending": planned - done,
            "score_pct": ds.company_score(planned, done, on_time)}


def build(weeks: int = 1, department: str = "", only: set[str] | None = None, today: date | None = None) -> dict:
    """`only`: the departments this person sees (None = all); `department`: just this one of them."""
    today = today or dp._today()
    settings = dp.get_settings()
    head, start, end = dp.period(weeks, None, today)
    names = _names(only)
    department = department or (next(iter(names)) if len(names) == 1 else "")  # a table with one line says nothing
    ids = [d for d in names if not department or d == department]
    every = db.rows("SELECT * FROM dept_systems ORDER BY added_at")
    systems = [s for s in every if s["department_id"] in ids]
    of = {s["id"]: s for s in systems}
    pairs = dp._stage_pairs(ids, start, end, today)
    jobs_of: dict[str, list[ds.StageJob]] = {}
    for d, j in pairs:
        jobs_of.setdefault(d, []).append(j)
        jobs_of.setdefault(j.system, []).append(j)

    before = start - timedelta(days=7 * weeks)
    since = min(before, head - timedelta(days=7 * (TREND_WEEKS - 1)))
    history = _history(ids, since, end)

    def week(r: dict) -> date:
        return since + timedelta(days=7 * r["week"])

    def line(jobs: list[ds.StageJob], old: list[dict]) -> dict:
        s = fms_weak.side(jobs, start, end, today)
        was = _pooled([r for r in old if before <= week(r) < start])["score_pct"]
        change = None if was is None or s["score_pct"] is None else round(s["score_pct"] - was, 2)
        return {**{k: v for k, v in s.items() if k != "worst"}, "grade": dp._graded(s, settings), "before": was, "change": change}

    def of_system(sid: str) -> dict:
        s = of[sid]
        return {"system_id": sid, "system": s["name"], "department_id": s["department_id"], "department": names[s["department_id"]]}

    scored = [s for s in systems if s["status"] == dp.ROLL_OUT and s["kind"] == "fms" and s["layout"]]
    by_system = [{**of_system(s["id"]), "name": s["name"], **line(jobs_of.get(s["id"], []),
                                                                  [r for r in history if r["system_id"] == s["id"]])} for s in scored]
    if department:
        rows = by_system
    else:
        rows = [{"department_id": d, "name": names[d], "systems": sum(1 for s in scored if s["department_id"] == d),
                 **line(jobs_of.get(d, []), [r for r in history if r["department_id"] == d])} for d in ids]

    trend = [head - timedelta(days=7 * i) for i in range(TREND_WEEKS - 1, -1, -1)]
    return {
        "week": head.isoformat(), "weeks": weeks, "start": start.isoformat(), "end": end.isoformat(), "today": today.isoformat(),
        "department": department, "departments": [{"id": d, "name": n} for d, n in names.items()], "settings": settings,
        "total": line([j for _, j in pairs], history),
        "trend": [{"week": w.isoformat(), **_pooled([r for r in history if week(r) == w])} for w in trend],
        **_waiting(pairs, today, ids, names, of, of_system),
        "rows": sorted(rows, key=_lowest),
        "people": _people(pairs, by_system, start, end, today, names, settings),
        "health": _health(every, systems, scored, ids, today, of_system),
    }


def _lowest(r: dict) -> tuple:
    return (r["score_pct"] is None, r["score_pct"] or 0, -r["planned"])


def _waiting(pairs, today: date, ids: list[str], names: dict[str, str], of: dict[str, dict], of_system) -> dict:
    """"now" and "stuck". Work of the running week is not in the period's jobs, so it is counted in the database."""
    first = ds.week_start(today, dp.get_settings()["week_start"])
    n = db.rows("SELECT count(*) FILTER (WHERE plan_date = %(today)s) AS due, count(*) FILTER (WHERE plan_date = %(today)s AND actual_date IS NULL) "
                "AS due_open, count(*) AS planned, count(actual_date) AS done FROM warehouse.dept_stage_jobs "
                "WHERE department_id = ANY(%(ids)s) AND plan_date BETWEEN %(first)s AND %(today)s", {"today": today, "first": first, "ids": ids})[0]
    done_today = db.rows("SELECT count(*) AS n FROM warehouse.dept_stage_jobs WHERE department_id = ANY(%s) AND actual_date = %s", (ids, today))[0]["n"]
    w = fms_weak.waiting(((d, j) for d, j in pairs if j.system in of), today, TOP)

    def named(r: dict) -> dict:
        return {**r, "department_id": r["department"], "department": names[r["department"]], **(of_system(r["system"]) if "system" in r else {})}

    def oldest(j: ds.StageJob) -> dict:
        sheet = of[j.system]["spreadsheet_id"]
        return {**of_system(j.system), "stage": j.stage, "doer": j.doer.strip(), "row_no": j.row_no, "row_key": j.row_key,
                "tab": j.tab or of[j.system]["tab"], "plan": j.plan.isoformat(), "days": (today - j.plan).days,
                "link": dp.SHEET_URL.format(sheet) if sheet else ""}

    return {"now": {"due_today": {"planned": n["due"], "open": n["due_open"]}, "done_today": done_today,
                    "this_week": {"start": first.isoformat(), "planned": n["planned"], "done": n["done"]},
                    "late_now": w["late_now"], "ages": w["ages"]},
            "stuck": {**{k: [named(r) for r in w[k]] for k in ("systems", "stages", "doers")}, "no_doer": w["no_doer"],
                      "oldest": [oldest(j) for _, j in w["oldest"]]}}


def _people(pairs, by_system: list[dict], start: date, end: date, today: date, names: dict[str, str], settings: dict) -> dict:
    """The lowest systems and doers, and the best doers, of those with enough jobs to be ranked. Nobody is in both lists,
    and nobody without a fault is among the lowest."""
    ranked = fms_weak.by_doer(pairs, start, end, today)["doers"]  # best first
    low = [r for r in ranked[::-1][:min(TOP, (len(ranked) + 1) // 2)] if r["score_pct"] < 0]

    def doer(r: dict) -> dict:
        return {"doer": r["doer"], "department_id": r["department"], "department": names[r["department"]], "grade": dp._graded(r, settings),
                **{k: r[k] for k in ("planned", "done", "late", "pending", "score_pct", "late_now")}}

    weak = [r for r in by_system if r["planned"] >= fms_weak.MIN_JOBS and r["score_pct"] < 0]
    return {"low_systems": sorted(weak, key=_lowest)[:TOP], "low_doers": [doer(r) for r in low],
            "best_doers": [doer(r) for r in ranked[:len(ranked) - len(low)][:TOP]], "min_jobs": fms_weak.MIN_JOBS}


def _health(every: list[dict], systems: list[dict], scored: list[dict], ids: list[str], today: date, of_system) -> dict:
    """How many rolled-out systems stand where, which of them need a person and why, and the connected ones nobody fills in.
    `every`: all systems, because a tab may be counted by one of another department."""
    look, taken = dp.to_check(every), dp._taken(every)
    out = [s for s in systems if s["status"] == dp.ROLL_OUT]
    states = {s["id"]: dp._state(s) for s in out}
    count = Counter(states.values())
    problems = []
    for s in out:
        state = states[s["id"]]
        if state not in NO_PERSON:
            problems.append((state, s, s["last_error"] if s["layout"] else dp._no_numbers(s, look.get(s["id"]))))
        elif state == "juda" and s["unparsed"]:
            n = s["unparsed"]
            problems.append(("dates", s, f"{n} {'date' if n == 1 else 'dates'} in its sheet can't be read, so those jobs are not in the score."))
        elif state == "juda" and (tabs := dp.uncounted_tabs(s, taken)):
            problems.append(("tabs", s, f"Nobody has decided whether the {'tab' if len(tabs) == 1 else 'tabs'} {', '.join(tabs[:5])} count too."))
    order = {k: i for i, k in enumerate(("login_gaya", "sheet_nahi_khuli", "layout_badla", "setup_baaki", "dates", "tabs"))}

    active = {r["system_id"] for r in db.rows("SELECT DISTINCT system_id FROM warehouse.dept_stage_jobs WHERE department_id = ANY(%s) "
                                              "AND actual_date > %s AND actual_date <= %s", (ids, today - timedelta(days=QUIET_DAYS), today))}
    quiet = [s["id"] for s in scored if s["id"] not in active]
    last = {r["system_id"]: r for r in db.rows(  # an Actual date after today is a typing mistake, not work done
        "SELECT system_id, max(actual_date) FILTER (WHERE actual_date <= %s) AS done, count(*) FILTER (WHERE actual_date IS NULL AND plan_date < %s) "
        "AS late FROM warehouse.dept_stage_jobs WHERE system_id = ANY(%s) GROUP BY 1", (today, today, quiet))} if quiet else {}
    nobody = [{**of_system(i), "last_done": last[i]["done"].isoformat() if i in last and last[i]["done"] else None,
               "late_now": last[i]["late"] if i in last else 0} for i in quiet]
    return {"total": len(out), "states": {k: count[k] for k in dp.STATES if k != "band"},
            "problems": [{**of_system(s["id"]), "state": k, "why": why} for k, s, why in sorted(problems, key=lambda p: order[p[0]])],
            "quiet": sorted(nobody, key=lambda q: (q["last_done"] or "", q["system"])), "quiet_days": QUIET_DAYS,
            "last_read_at": max((s["last_read_at"] for s in scored if s["last_read_at"]), default=None)}


def jobs(what: str, department: str = "", only: set[str] | None = None, today: date | None = None) -> list[dict]:
    """The jobs behind one of the page's counts, longest waiting first, at most MAX_JOBS."""
    today = today or dp._today()
    args: list = [[d for d in _names(only) if not department or d == department]]
    if what in ("late", *fms_weak.AGES):
        first, last = fms_weak.AGES.get(what, (1, None))
        where = "j.actual_date IS NULL AND j.plan_date <= %s" + (" AND j.plan_date >= %s" if last else "")
        args += [today - timedelta(days=n) for n in (first, last) if n]
    elif what == "due_today":
        where = "j.actual_date IS NULL AND j.plan_date = %s"
        args.append(today)
    elif what == "done_today":
        where = "j.actual_date = %s"
        args.append(today)
    else:
        raise ValueError("Unknown list of jobs")
    rows = db.rows(f"{dp._JOB_ROWS}j.department_id = ANY(%s) AND {where} ORDER BY j.plan_date, j.system, j.row_no, j.stage LIMIT %s", (*args, MAX_JOBS))
    return [dp._job_out(r, today) for r in rows]
