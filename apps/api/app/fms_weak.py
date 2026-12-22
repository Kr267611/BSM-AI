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
