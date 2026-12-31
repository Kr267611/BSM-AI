"""The FMS dashboard (`/fms`, first tab): everything that is and is not happening in the systems, from all departments down to
one department, one of its systems, or one doer. Every level has the same numbers.

Every number is the other tabs' number: the same jobs (departments._stage_pairs) and the same maths (fms_weak, dept_score).
"""

import json
from collections import Counter
from collections.abc import Callable
from datetime import date, timedelta

from . import db, departments as dp, dept_score as ds, fms_match, fms_method, fms_people, fms_weak
from .dept_score import StageJob

TREND_WEEKS = 8
QUIET_DAYS = 14   # a connected system in which nothing was marked done for this long
TOP = 5           # rows in each short list
TASKS = 10        # tasks stuck longest, tasks done latest, weak doers
STAGE_DOERS = 6   # people named at one stage
DOER_DAYS = 90    # who worked at a stage: people with a job planned in these last days, or an open one
MAX_JOBS = 300    # jobs behind a count
MAX_DAYS = 366    # the longest period picked by hand
NO_PERSON = ("juda", "sirf_link", "band")  # states that wait for nobody
JOBS = "warehouse.dept_stage_jobs j"
# The counts of the period: which of its jobs each one is. {end}: its last day; work done after it is pending (dept_score).
COUNTS = {"planned": "TRUE", "done": "j.actual_date <= {end}", "on_time": "j.actual_date <= LEAST(j.plan_date, {end})",
          "delayed": "(j.actual_date > j.plan_date AND j.actual_date <= {end})", "pending": "(j.actual_date IS NULL OR j.actual_date > {end})",
          "minus": "(j.actual_date IS NULL OR j.actual_date > LEAST(j.plan_date, {end}))"}  # what costs score: pending in full, delayed by half


class Scope:
    """What the page is about: all departments a person sees (`only`; None = all), one of them, one system, or one doer (a name
    inside one department). `where` / `args`: its jobs in SQL."""

    def __init__(self, department: str = "", system: str = "", doer: str = "", only: set[str] | None = None, stage: str = "", tab: str = ""):
        self.names = {d["id"]: d["name"] for d in dp.list_departments() if only is None or d["id"] in only}
        if department and department not in self.names:
            raise KeyError("Department not found")
        self.every = db.rows("SELECT * FROM dept_systems ORDER BY added_at")
        self.system = next((s for s in self.every if s["id"] == system and s["department_id"] in self.names), None)
        if system and (not self.system or department not in ("", self.system["department_id"])):
            raise KeyError("System not found")
        # A person with one department starts in it: a table with one line says nothing.
        self.department = department or (self.system or {}).get("department_id", "") or (next(iter(self.names)) if len(self.names) == 1 else "")
        self.doer = " ".join(doer.split())
        if self.doer and not self.department:
            raise ValueError("Pick the doer's department")
        if self.doer:  # a link may have another way to write the name
            self.doer = fms_people.find([self.department], self.doer).get(self.department, self.doer)
        self.level = "doer" if self.doer else "system" if self.system else "department" if self.department else "all"
        self.ids = [d for d in self.names if not self.department or d == self.department]
        self.systems = [s for s in self.every if s["department_id"] in self.ids and (not self.system or s is self.system)]
        self.of = {s["id"]: s for s in self.systems}
        parts, self.args = ["j.department_id = ANY(%s)"], [self.ids]
        if self.system:
            parts.append("j.system_id = %s")
            self.args.append(self.system["id"])
        if self.doer:  # one person is typed in several ways: "Asha", "asha "
            want = ds.normal_doer(self.doer)
            typed = db.rows("SELECT DISTINCT doer FROM warehouse.dept_stage_jobs WHERE department_id = %s", (self.department,))
            parts.append("j.doer = ANY(%s)")
            self.args.append([r["doer"] for r in typed if ds.normal_doer(r["doer"]) == want])
        if stage:
            parts.append("j.stage = %s")
            self.args.append(stage)
        if tab:  # jobs read before they had a tab are in the system's only one
            parts.append("COALESCE(NULLIF(j.tab, ''), (SELECT x.tab FROM dept_systems x WHERE x.id = j.system_id)) = %s")
            self.args.append(tab)
        self.where = " AND ".join(parts)

    def pairs(self, start: date, end: date, today: date) -> list[tuple[str, StageJob]]:
        """The period's jobs and the open old ones."""
        out = dp._stage_pairs(self.ids, start, end, today, self.system["id"] if self.system else None)
        want = ds.normal_doer(self.doer)
        return [(d, j) for d, j in out if j.system in self.of and (not want or ds.normal_doer(j.doer) == want)]

    def named(self, system_id: str) -> dict:
        s = self.of[system_id]
        return {"system_id": system_id, "system": s["name"], "department_id": s["department_id"], "department": self.names[s["department_id"]]}


def _period(weeks: int, first: date | None, last: date | None, today: date) -> tuple[date, date, date]:
    """(last full week, first day, last day) of `weeks` full weeks, or of the days picked by hand. weeks 0: the days the company
    scores, this month to yesterday."""
    if not first and not last:
        if weeks:
            return dp.period(weeks, None, today)
        first, last = fms_match.month_to_date(today)
    if not first or not last:
        raise ValueError("Pick both a first and a last day")
    if first > last:
        raise ValueError("The first day is after the last day")
    if last > today:
        raise ValueError("The last day can't be after today")
    if (last - first).days >= MAX_DAYS:
        raise ValueError(f"Pick at most {MAX_DAYS} days")
    return ds.week_start(last + timedelta(days=1), dp.get_settings()["week_start"]) - timedelta(days=7), first, last


def _history(scope: Scope, start: date, end: date, *, weekly: bool = False) -> list[dict]:
    """Planned / done / on time per system: many weeks, so counted in the database. `weekly`: also per week from `start`,
    each with what was done by its own last day."""
    week, until = ("(j.plan_date - p.first) / 7", "(p.first + (j.plan_date - p.first) / 7 * 7 + 6)") if weekly else ("0", "p.last")
    return db.rows(f"SELECT j.department_id, j.system_id, {week} AS week, count(*) AS planned, "
                   f"count(*) FILTER (WHERE {COUNTS['done'].format(end=until)}) AS done, count(*) FILTER (WHERE {COUNTS['on_time'].format(end=until)}) AS on_time "
                   f"FROM (SELECT %s::date AS first, %s::date AS last) p, {JOBS} WHERE {scope.where} AND j.plan_date BETWEEN p.first AND p.last GROUP BY 1, 2, 3",
                   (start, end, *scope.args))


def _pooled(rows: list[dict]) -> dict:
    planned, done, on_time = (sum(r[k] for r in rows) for k in ("planned", "done", "on_time"))
    return {"planned": planned, "done": done, "late": done - on_time, "pending": planned - done,
            "score_pct": ds.company_score(planned, done, on_time)}


def _lowest(r: dict) -> tuple:
    return (r["score_pct"] is None, r["score_pct"] or 0, -r["planned"], -r["late_now"], r.get("doer", r["name"]).casefold())


def build(weeks: int = 1, department: str = "", system: str = "", doer: str = "", only: set[str] | None = None,
          today: date | None = None, first: date | None = None, last: date | None = None) -> dict:
    """`first` and `last`: the days picked by hand, instead of `weeks` full weeks."""
    today = today or dp._today()
    settings = dp.get_settings()
    head, start, end = _period(weeks, first, last, today)
    scope = Scope(department, system, doer, only)
    pairs = scope.pairs(start, end, today)

    earlier = _history(scope, start - (end - start) - timedelta(days=1), start - timedelta(days=1))  # as many days before
    since = head - timedelta(days=7 * (TREND_WEEKS - 1))
    weekly = _history(scope, since, head + timedelta(days=6), weekly=True)

    def line(jobs: list[StageJob], old: list[dict] | None = None) -> dict:
        """One row's numbers; with `old`, its counts of as many days before, also the change."""
        s = fms_weak.side(jobs, start, end, today)
        out = {**{k: v for k, v in s.items() if k != "worst"}, "minus": s["late"] + s["pending"], "grade": dp._graded(s, settings)}
        if old is None:
            return out
        was = _pooled(old)["score_pct"]
        return {**out, "before": was, "change": None if was is None or s["score_pct"] is None else round(s["score_pct"] - was, 2)}

    def split(key: Callable[[str, StageJob], str]) -> dict[str, list[StageJob]]:
        out: dict[str, list[StageJob]] = {}
        for d, j in pairs:
            out.setdefault(key(d, j), []).append(j)
        return out

    scored = [s for s in scope.systems if s["status"] == dp.ROLL_OUT and s["kind"] == "fms" and s["layout"]]
    by_system = split(lambda _, j: j.system)
    about = {r["system_id"]: r["about"] for r in db.rows("SELECT system_id, about FROM dept_methods WHERE system_id = ANY(%s)", ([s["id"] for s in scored],))}
    systems = [{**scope.named(s["id"]), "name": s["name"], "about": about.get(s["id"], ""), **line(by_system.get(s["id"], []), [r for r in earlier if r["system_id"] == s["id"]])}
               for s in scored if scope.level != "doer" or s["id"] in by_system]
    if scope.level == "doer":  # what each system took from the doer's score; together they are the score
        every = sum(r["planned"] for r in systems)
        for r in systems:
            r["minus_points"] = None if r["score_pct"] is None else round(r["score_pct"] * r["planned"] / every, 2) + 0.0

    def departments() -> list[dict]:
        jobs = split(lambda d, _: d)
        return [{"department_id": d, "name": scope.names[d], "systems": sum(1 for s in scored if s["department_id"] == d),
                 **line(jobs.get(d, []), [r for r in earlier if r["department_id"] == d])} for d in scope.ids]

    def doers(mine: list[StageJob] | None = None) -> list[dict]:
        groups: dict[tuple[str, str], list[StageJob]] = {}
        for d, j in pairs if mine is None else [(scope.department, j) for j in mine]:
            groups.setdefault((d, ds.normal_doer(j.doer)), []).append(j)
        rows = []
        for (d, _), jobs in groups.items():
            name = " ".join(jobs[0].doer.split())
            rows.append({"doer": name, "name": name or "No doer name", "department_id": d, "department": scope.names[d], **line(jobs)})
        return rows

    def seen(rows: list[dict]) -> list[dict]:
        return sorted((r for r in rows if r["planned"] or r["late_now"]), key=_lowest)

    def at_stage(jobs: list[StageJob]) -> dict:
        """In one system: the stage's place in the sheet, and, when it is not about one doer, its doers, weakest first."""
        place = {"no": order.get(jobs[0].stage, len(order) + 1)} if scope.system else {}
        return {**place, "doers": seen(doers(jobs))} if scope.level == "system" else place

    def stages() -> list[dict]:
        said = {(m["system_id"], s["name"]): {"how": s["how"], "when": s["when"]}
                for m in db.rows("SELECT system_id, sheet FROM dept_methods WHERE system_id = ANY(%s) AND sheet<>''", (list(by_system),))
                for p in json.loads(m["sheet"]) for s in p["stages"]}
        return [{"stage": jobs[0].stage, "name": jobs[0].stage, **scope.named(jobs[0].system),
                 **said.get((jobs[0].system, jobs[0].stage), {"how": "", "when": ""}), **at_stage(jobs), **line(jobs)}
                for jobs in split(lambda _, j: f"{j.system}|{j.stage}").values()]

    tables = {"all": {"departments": departments, "doers": doers}, "department": {"systems": lambda: systems, "doers": doers},
              "system": {"doers": doers, "stages": stages}, "doer": {"systems": lambda: systems, "stages": stages}}[scope.level]
    order: dict[str, int] = {}
    for _, x in dp.counted(scope.system) if scope.system else []:
        for st in x["stages"]:
            order.setdefault(st["name"], len(order) + 1)
    trend = [head - timedelta(days=7 * i) for i in range(TREND_WEEKS - 1, -1, -1)]
    one = scope.system
    total = line([j for _, j in pairs], earlier)
    total["not_done_pct"], total["not_on_time_pct"] = ds.two_scores(total["planned"], total["done"], total["done_on_time"])
    return {
        "week": head.isoformat(), "weeks": 0 if first else weeks, "start": start.isoformat(), "end": end.isoformat(), "today": today.isoformat(),
        "level": scope.level, "department": scope.department, "system": one["id"] if one else "", "doer": scope.doer,
        "names": {"department": scope.names.get(scope.department, ""), "system": one["name"] if one else "", "doer": scope.doer},
        "departments": [{"id": d, "name": n} for d, n in scope.names.items()], "settings": settings,
        "sheet": {"link": _sheet(one), "last_read_at": one["last_read_at"], "last_error": one["last_error"]} if one else None,
        "how": _how(scope, today) if scope.level == "system" else None, "match": _match(scope, scored),
        "tables": {k: sorted(rows(), key=_lowest) if k in ("departments", "systems") else seen(rows())
                   for k, rows in tables.items()},
        "total": total,
        "trend": [{"week": w.isoformat(), **_pooled([r for r in weekly if r["week"] == i])} for i, w in enumerate(trend)],
        **_waiting(scope, pairs, start, end, today),
        "people": _people(scope, pairs, systems, start, end, today, settings),
        "health": _health(scope, scored, today),
    }


def _how(scope: Scope, today: date) -> dict:
    """How the open system works (fms_method.page), with what waits at each stage now. "looked": its sheet was read for it."""
    s = scope.system
    people = {"people": {k: s[k] for k in ("pc", "hod", "owner")}}
    m = next(iter(db.rows("SELECT sheet, extra FROM dept_methods WHERE system_id=%s AND sheet<>''", (s["id"],))), None)
    if not m or not s["layout"]:
        return {**people, "parts": [], "notes": [], "checks": [], "looked": False}
    rows = db.rows(f"SELECT COALESCE(NULLIF(j.tab, ''), %s) AS tab, j.stage, j.doer, count(*) AS n, count(*) FILTER (WHERE j.actual_date IS NULL) AS open, "
                   "count(*) FILTER (WHERE j.actual_date IS NULL AND j.plan_date < %s) AS late, min(j.plan_date) FILTER (WHERE j.actual_date IS NULL) AS first "
                   f"FROM {JOBS} WHERE {scope.where} AND (j.actual_date IS NULL OR j.plan_date >= %s) GROUP BY 1, 2, 3 ORDER BY n DESC",
                   (s["tab"], today, *scope.args, today - timedelta(days=DOER_DAYS)))
    now: dict[tuple, dict] = {}
    for r in rows:
        at = now.setdefault((r["tab"], r["stage"]), {"open": 0, "late": 0, "longest": 0, "doers": {}})
        at["open"] += r["open"]
        at["late"] += r["late"]
        at["longest"] = max(at["longest"], (today - r["first"]).days if r["first"] else 0)
        if who := " ".join(r["doer"].split()):
            at["doers"].setdefault(ds.normal_doer(who), who)
    for at in now.values():
        at["more_doers"], at["doers"] = max(0, len(at["doers"]) - STAGE_DOERS), list(at["doers"].values())[:STAGE_DOERS]
    items = db.rows(f"SELECT tab, count(*) AS all, count(*) FILTER (WHERE open) AS running FROM (SELECT COALESCE(NULLIF(j.tab, ''), %s) AS tab, j.row_no, "
                    f"bool_or(j.actual_date IS NULL) AS open FROM {JOBS} WHERE {scope.where} GROUP BY 1, 2) x GROUP BY 1", (s["tab"], *scope.args))
    page = fms_method.page(json.loads(m["sheet"]), json.loads(m["extra"]) if m["extra"] else None,
                           {"stages": now, "items": {r.pop("tab"): r for r in items}}, json.loads(s["health"] or "{}"))
    return {**people, **page, "looked": True}


def _match(scope: Scope, scored: list[dict]) -> dict | None:
    """Whether the sheets' own score tabs count the same as BSM AI (fms_match): of the open system, or how many do and which do
    not. None: not compared yet, or the page of a doer."""
    said = dp.matches(scored)
    if scope.level == "system":
        return said.get(scope.system["id"])
    if scope.level == "doer":
        return None
    states = Counter(m["state"] for m in said.values())
    return {"same": states["same"], "none": states["none"], "waiting": len(scored) - len(said),
            "differs": [{**scope.named(s["id"]), **m} for s in scored if (m := said.get(s["id"])) and m["state"] == "differs"]}


def _sheet(s: dict) -> str:
    return dp.SHEET_URL.format(s["spreadsheet_id"]) if s["spreadsheet_id"] else ""


def _waiting(scope: Scope, pairs, start: date, end: date, today: date) -> dict:
    """"now", "stuck" and "tasks". Work of the running week is not in the period's jobs, so it is counted in the database."""
    first = ds.week_start(today, dp.get_settings()["week_start"])
    n = db.rows("SELECT count(*) FILTER (WHERE j.plan_date = %s) AS due, count(*) FILTER (WHERE j.plan_date = %s AND j.actual_date IS NULL) AS due_open, "
                f"count(*) AS planned, count(j.actual_date) AS done FROM {JOBS} WHERE {scope.where} AND j.plan_date BETWEEN %s AND %s",
                (today, today, *scope.args, first, today))[0]
    done_today = db.rows(f"SELECT count(*) AS n FROM {JOBS} WHERE {scope.where} AND j.actual_date = %s", (*scope.args, today))[0]["n"]
    w = fms_weak.waiting(pairs, today, TOP, TASKS)

    def named(r: dict) -> dict:
        return {**r, "department_id": r["department"], "department": scope.names[r["department"]], **(scope.named(r["system"]) if "system" in r else {})}

    def task(j: StageJob) -> dict:
        s = scope.of[j.system]
        return {**scope.named(j.system), "stage": j.stage, "doer": " ".join(j.doer.split()), "row_no": j.row_no, "row_key": j.row_key,
                "tab": j.tab or s["tab"], "plan": j.plan.isoformat(), "actual": j.actual.isoformat() if j.actual else None,
                "days": ((j.actual or today) - j.plan).days, "link": _sheet(s)}

    return {"now": {"due_today": {"planned": n["due"], "open": n["due_open"]}, "done_today": done_today,
                    "this_week": {"start": first.isoformat(), "planned": n["planned"], "done": n["done"]},
                    "late_now": w["late_now"], "ages": w["ages"]},
            "stuck": {**{k: [named(r) for r in w[k]] for k in ("systems", "stages", "doers")}, "no_doer": w["no_doer"]},
            "tasks": {"stuck": [task(j) for _, j in w["oldest"]],
                      "delayed": [task(j) for _, j in fms_weak.most_delayed(pairs, start, end, TASKS)]}}


def _people(scope: Scope, pairs, systems: list[dict], start: date, end: date, today: date, settings: dict) -> dict:
    """The lowest systems and doers, and the best doers, of those with enough jobs to be ranked. Nobody is in both lists,
    and nobody without a fault is among the lowest."""
    ranked = fms_weak.by_doer(pairs, start, end, today)["doers"]  # best first
    low = [r for r in ranked[::-1][:min(TASKS, (len(ranked) + 1) // 2)] if r["score_pct"] < 0]

    def doer(r: dict) -> dict:
        return {"doer": " ".join(r["doer"].split()), "department_id": r["department"], "department": scope.names[r["department"]],
                "grade": dp._graded(r, settings), **{k: r[k] for k in ("planned", "done", "late", "pending", "score_pct", "late_now")}}

    weak = [r for r in systems if r["planned"] >= fms_weak.MIN_JOBS and r["score_pct"] < 0]
    return {"low_systems": sorted(weak, key=_lowest)[:TOP], "low_doers": [doer(r) for r in low],
            "best_doers": [doer(r) for r in ranked[:len(ranked) - len(low)][:TOP]], "min_jobs": fms_weak.MIN_JOBS}


def _health(scope: Scope, scored: list[dict], today: date) -> dict:
    """How many rolled-out systems stand where, which of them need a person and why, and the connected ones nobody fills in."""
    look = dp.to_check(scope.every)  # all systems: a tab may be counted by another department's
    out = [s for s in scope.systems if s["status"] == dp.ROLL_OUT]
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
    order = {k: i for i, k in enumerate(("login_gaya", "sheet_nahi_khuli", "layout_badla", "setup_baaki", "dates"))}

    active = {r["system_id"] for r in db.rows(f"SELECT DISTINCT j.system_id FROM {JOBS} WHERE j.department_id = ANY(%s) "
                                              "AND j.actual_date > %s AND j.actual_date <= %s", (scope.ids, today - timedelta(days=QUIET_DAYS), today))}
    quiet = [s["id"] for s in scored if s["id"] not in active]
    last = {r["system_id"]: r for r in db.rows(  # an Actual date after today is a typing mistake, not work done
        "SELECT j.system_id, max(j.actual_date) FILTER (WHERE j.actual_date <= %s) AS done, count(*) FILTER (WHERE j.actual_date IS NULL AND j.plan_date < %s) "
        f"AS late FROM {JOBS} WHERE j.system_id = ANY(%s) GROUP BY 1", (today, today, quiet))} if quiet else {}
    nobody = [{**scope.named(i), "last_done": last[i]["done"].isoformat() if i in last and last[i]["done"] else None,
               "late_now": last[i]["late"] if i in last else 0} for i in quiet]
    return {"total": len(out), "states": {k: count[k] for k in dp.STATES if k != "band"},
            "problems": [{**scope.named(s["id"]), "state": k, "why": why} for k, s, why in sorted(problems, key=lambda p: order[p[0]])],
            "quiet": sorted(nobody, key=lambda q: (q["last_done"] or "", q["system"])), "quiet_days": QUIET_DAYS,
            "last_read_at": max((s["last_read_at"] for s in scored if s["last_read_at"]), default=None)}


def jobs(what: str, weeks: int = 1, department: str = "", system: str = "", doer: str = "", stage: str = "", tab: str = "",
         only: set[str] | None = None, today: date | None = None, first: date | None = None, last: date | None = None) -> list[dict]:
    """The jobs behind one of the page's counts, at most MAX_JOBS: the longest waiting first; in the period the most days behind."""
    today = today or dp._today()
    scope = Scope(department, system, doer, only, stage, tab)
    _, start, end = _period(weeks, first, last, today)
    order = "j.plan_date"
    if what in COUNTS:
        where = f"j.plan_date BETWEEN %s AND %s AND {COUNTS[what].format(end='%s::date')}"
        args = [start, *[end] * (where.count("%s") - 1), today]
        order = "COALESCE(j.actual_date, %s) - j.plan_date DESC, j.plan_date"
    elif what in ("late", *fms_weak.AGES):
        least, most = fms_weak.AGES.get(what, (1, None))
        where = "j.actual_date IS NULL AND j.plan_date <= %s" + (" AND j.plan_date >= %s" if most else "")
        args = [today - timedelta(days=n) for n in (least, most) if n]
    elif what == "open":
        where, args = "j.actual_date IS NULL", []
    elif what == "due_today":
        where, args = "j.actual_date IS NULL AND j.plan_date = %s", [today]
    elif what == "done_today":
        where, args = "j.actual_date = %s", [today]
    else:
        raise ValueError("Unknown list of jobs")
    rows = db.rows(f"{dp._JOB_ROWS}{scope.where} AND {where} ORDER BY {order}, j.system, j.row_no, j.stage LIMIT %s", (*scope.args, *args, MAX_JOBS))
    return [dp._job_out(r, today) for r in rows]
