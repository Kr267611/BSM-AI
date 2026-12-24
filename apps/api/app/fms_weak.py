"""Weak spots of the FMS panel: the weakest systems, stages and doers over a period. Pure: no database, no Google.

Every number is the company score (dept_score.score_range) of the stage-jobs planned in the period, pooled, never
averaged weeks. A doer with fewer than `min_jobs` planned jobs is left out of the doer lists, because one late job
would put them at -50. Jobs without a doer count for their system only. Lists are lowest score first.
"""

from datetime import date
from typing import Callable, Iterable

from . import dept_score as ds
from .dept_score import StageJob

MIN_JOBS = 5
# Late jobs by how long they wait: name -> first and last day (None: no end).
AGES: dict[str, tuple[int, int | None]] = {"late_week": (1, 7), "late_month": (8, 30), "late_old": (31, None)}


def _order(row: dict) -> tuple:
    return (row["score_pct"], -row["planned"])


def _groups(items: list[tuple[str, StageJob]], key: Callable[[str, StageJob], tuple]) -> dict[tuple, list[StageJob]]:
    out: dict[tuple, list[StageJob]] = {}
    for dept, j in items:
        out.setdefault(key(dept, j), []).append(j)
    return out


def breakdown(jobs: Iterable[tuple[str, StageJob]], start: date, end: date, today: date,
              min_jobs: int = MIN_JOBS) -> dict:
    """`jobs`: (department id, stage-job) pairs; StageJob.system holds the system id.

    systems:      every system with a job in the period, with "late_now" (open jobs planned before today, any date)
                  and "weakest_stage" (lowest-scoring stage with at least min_jobs, or None)
    system_doers: one row per doer x system with at least min_jobs
    doers:        one row per doer x department with at least min_jobs, and their score in each system
    few:          doer x system rows left out for having fewer than min_jobs
    """
    every = list(jobs)
    inside = [(d, j) for d, j in every if start <= j.plan <= end]
    late_now: dict[tuple, int] = {}
    for d, j in every:
        if j.actual is None and j.plan < today:
            late_now[(d, j.system)] = late_now.get((d, j.system), 0) + 1
    shown: dict[str, str] = {}
    for _, j in inside:
        if ds.normal_doer(j.doer):
            shown.setdefault(ds.normal_doer(j.doer), j.doer.strip())

    def scored(group: list[StageJob]) -> dict:
        return ds.score_range(group, start, end)

    systems = []
    for (d, sid), group in _groups(inside, lambda d, j: (d, j.system)).items():
        stages = [{"stage": st, **scored(g)} for (st,), g in _groups([(d, j) for j in group],
                                                                     lambda _, j: (j.stage,)).items()]
        stages = [s for s in stages if s["planned"] >= min_jobs]
        systems.append({"department": d, "system": sid, **scored(group), "late_now": late_now.get((d, sid), 0),
                        "weakest_stage": min(stages, key=_order) if stages else None})

    named = [(d, j) for d, j in inside if ds.normal_doer(j.doer)]
    pairs = {k: scored(g) for k, g in _groups(named, lambda d, j: (d, j.system, ds.normal_doer(j.doer))).items()}
    system_doers = [{"department": d, "system": sid, "doer": shown[who], **s}
                    for (d, sid, who), s in pairs.items() if s["planned"] >= min_jobs]

    doers = []
    for (d, who), group in _groups(named, lambda d, j: (d, ds.normal_doer(j.doer))).items():
        s = scored(group)
        if s["planned"] < min_jobs:
            continue
        mine = [{"system": sid, **v} for (dd, sid, w), v in pairs.items() if dd == d and w == who]
        doers.append({"department": d, "doer": shown[who], **s, "systems": sorted(mine, key=_order)})

    return {"systems": sorted(systems, key=_order), "system_doers": sorted(system_doers, key=_order),
            "doers": sorted(doers, key=_order), "few": sum(1 for s in pairs.values() if s["planned"] < min_jobs)}


def side(jobs: Iterable[StageJob], start: date, end: date, today: date) -> dict:
    """One line of the System-wise tab, for one system or all of them together: the score of the jobs planned in the
    period, and their delay.

    delayed / avg_delay: the period's jobs behind their plan (done late, or open after the Plan date) and their average
                         delay in days; jobs on time are not in it
    late_now / worst:    open jobs planned before today, whatever their week, and the one waiting longest
    """
    every = list(jobs)
    behind = [((j.actual or today) - j.plan).days for j in every if start <= j.plan <= end and (j.actual or today) > j.plan]
    late = ds.late_now(every, today)
    worst = min(late, key=lambda j: (j.plan, j.row_no), default=None)
    return {**ds.score_range(every, start, end), "delayed": len(behind),
            "avg_delay": round(sum(behind) / len(behind), 1) if behind else None, "late_now": len(late),
            "worst": worst and {"stage": worst.stage, "doer": worst.doer, "row_no": worst.row_no, "row_key": worst.row_key, "tab": worst.tab,
                                "plan": worst.plan.isoformat(), "days": (today - worst.plan).days}}


def _longest_wait(rows: list[dict]) -> dict | None:
    """The "worst" of the row whose open job waits longest, with that row's system."""
    row = max((r for r in rows if r["worst"]), key=lambda r: r["worst"]["days"], default=None)
    return row and {**row["worst"], "system": row["system"]}


def by_doer(jobs: Iterable[tuple[str, StageJob]], start: date, end: date, today: date, min_jobs: int = MIN_JOBS) -> dict:
    """Every doer (a name inside one department) in one list. `jobs`: (department id, stage-job) pairs.

    doers:   those with at least min_jobs planned in the period, best score first, more jobs first on the same score; each
             a `side` line with "systems", the same line per system, weakest first
    few:     the others with a job in the period or an old one still open; too little work to be ranked
    no_name: department id -> jobs of the period without a doer name; they count for their system only
    """
    ranked, few, no_name = [], [], {}
    for (d, who), group in _groups(list(jobs), lambda d, j: (d, ds.normal_doer(j.doer))).items():
        inside = [j for j in group if start <= j.plan <= end]
        if not who:
            if inside:
                no_name[d] = len(inside)
            continue
        line = side(group, start, end, today)
        if not line["planned"] and not line["late_now"]:
            continue
        systems = [{"system": sid, **side(g, start, end, today)}
                   for (sid,), g in _groups([(d, j) for j in group], lambda _, j: (j.system,)).items()]
        systems = sorted((s for s in systems if s["planned"] or s["late_now"]),
                         key=lambda s: (s["score_pct"] is None, s["score_pct"] or 0, -s["planned"]))
        row = {"department": d, "doer": (inside or group)[0].doer.strip(), **line, "worst": _longest_wait(systems), "systems": systems}
        (ranked if line["planned"] >= min_jobs else few).append(row)
    return {"doers": sorted(ranked, key=lambda r: (-r["score_pct"], -r["planned"], r["doer"])),
            "few": sorted(few, key=lambda r: (-r["planned"], -r["late_now"], r["doer"])), "no_name": no_name}


def waiting(jobs: Iterable[tuple[str, StageJob]], today: date, top: int = 5, oldest: int = 5) -> dict:
    """The dashboard's "Late now": open jobs planned before today, any week. `jobs`: (department id, stage-job) pairs.

    ages:                   how many wait how long (AGES)
    systems, stages, doers: the `top` with the most of them, "days" = their longest wait, which breaks a tie
    no_doer:                those without a doer name, who are in no doer's line
    oldest:                 the `oldest` pairs waiting longest
    """
    late = [(d, j) for d, j in jobs if j.actual is None and j.plan < today]
    days = [(today - j.plan).days for _, j in late]

    def most(key: Callable[[str, StageJob], tuple], names: tuple[str, ...]) -> list[dict]:
        rows = [{**dict(zip(names, k)), "late_now": len(g), "days": max((today - j.plan).days for j in g), "_job": g[0]}
                for k, g in _groups(late, key).items()]
        return sorted(rows, key=lambda r: (-r["late_now"], -r["days"], *(r[n] for n in names)))

    doers = [r for r in most(lambda d, j: (d, ds.normal_doer(j.doer)), ("department", "doer")) if r["doer"]]
    out = {"systems": most(lambda d, j: (d, j.system), ("department", "system")),
           "stages": most(lambda d, j: (d, j.system, j.stage), ("department", "system", "stage")),
           "doers": [{**r, "doer": " ".join(r["_job"].doer.split())} for r in doers]}
    return {"late_now": len(late), "ages": {k: sum(1 for n in days if n >= a and (b is None or n <= b)) for k, (a, b) in AGES.items()},
            **{k: [{n: v for n, v in r.items() if n != "_job"} for r in rows[:top]] for k, rows in out.items()},
            "no_doer": sum(1 for _, j in late if not ds.normal_doer(j.doer)),
            "oldest": sorted(late, key=lambda x: (x[1].plan, x[1].system, x[1].row_no))[:oldest]}


def most_delayed(jobs: Iterable[tuple[str, StageJob]], start: date, end: date, top: int) -> list[tuple[str, StageJob]]:
    """The period's jobs that were done, but longest after their Plan date."""
    late = [(d, j) for d, j in jobs if start <= j.plan <= end and j.actual and j.actual > j.plan]
    return sorted(late, key=lambda x: (x[1].plan - x[1].actual, x[1].system, x[1].row_no))[:top]
