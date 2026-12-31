"""Weekly MIS score from FMS stage-jobs (the company's formula, skills/fms.md). Pure: no database, no Google.

A stage-job is one stage of one FMS row that has a Plan date. For a week:
  Planned = stage-jobs whose Plan falls in the week; Done = of those, Actual filled and not after the week's last day;
  on time = Actual <= Plan; Late = Done - on time (done after Plan); Pending = Planned - Done.
  Score = -(Pending + Late / 2) / Planned x 100   (same as the company's Task Count / MIS Summary sheets)
Work done after the last day is pending for that week, as in the score tab ("Data Feeder") of the company's sheets.
0 is perfect, -100 is nothing done. Groups (doer, system, department) pool their jobs; they never average.
Each job is counted once, so a job still pending is not counted again on later days.
"""

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from datetime import date, timedelta
from typing import Callable, Iterable


@dataclass(frozen=True)
class StageJob:
    system: str
    row_no: int
    row_key: str
    stage: str
    doer: str
    plan: date
    actual: date | None
    tab: str = ""


def week_start(d: date, first_weekday: int = 0) -> date:
    """The first day of d's week; first_weekday 0 = Monday ... 6 = Sunday."""
    return d - timedelta(days=(d.weekday() - first_weekday) % 7)


def company_score(planned: int, done: int, on_time: int) -> float | None:
    """-(Pending + Late / 2) / Planned x 100, rounded half-up to 2 places like the sheets; None when nothing planned."""
    if planned <= 0:
        return None
    exact = -Fraction(2 * (planned - done) + (done - on_time), 2 * planned) * 100
    value = Decimal(exact.numerator) / Decimal(exact.denominator)
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) + 0.0  # + 0.0 turns -0.0 into 0.0


def two_scores(planned: int, done: int, on_time: int) -> tuple[float | None, float | None]:
    """The two percentages of a sheet's own score tab: work not done (of the planned), and not done on time (of the done)."""
    def share(part: int, whole: int) -> float | None:
        return company_score(whole, part, part)
    return share(done, planned), share(on_time, done)


def score_range(jobs: Iterable[StageJob], start: date, end: date, *, whenever: bool = False) -> dict:
    """Score for stage-jobs whose Plan is between start and end, both days included (like a sheet's From/To).
    `whenever`: work done after `end` counts as late instead of pending, as in a doer's own scoring sheet."""
    planned = done = on_time = 0
    for j in jobs:
        if start <= j.plan <= end:
            planned += 1
            if j.actual is not None and (whenever or j.actual <= end):
                done += 1
                on_time += j.actual <= j.plan
    return {"planned": planned, "done": done, "done_on_time": on_time, "late": done - on_time,
            "pending": planned - done, "score_pct": company_score(planned, done, on_time)}


def score(jobs: Iterable[StageJob], week: date) -> dict:
    return score_range(jobs, week, week + timedelta(days=6))


def scores_by(jobs: Iterable[StageJob], week: date, key: Callable[[StageJob], str]) -> dict[str, dict]:
    groups: dict[str, list[StageJob]] = {}
    for j in jobs:
        groups.setdefault(key(j), []).append(j)
    return {k: score(v, week) for k, v in groups.items()}


def headline(s: dict) -> float | None:
    """The one number a week is judged by: the company score."""
    return s.get("score_pct")


def grade(s: dict, yellow: float = -10, red: float = -25) -> tuple[str, str]:
    w = headline(s)
    if w is None:
        return "none", "—"
    if w >= yellow:
        return "green", "Good"
    if w >= red:
        return "yellow", "Watch"
    return "red", "Poor"


def trend(this: dict, prev: dict, step: float = 2) -> str:
    a, b = headline(this), headline(prev)
    if a is None or b is None:
        return "flat"
    return "up" if a - b > step else "down" if b - a > step else "flat"


def late_now(jobs: Iterable[StageJob], today: date) -> list[StageJob]:
    return [j for j in jobs if j.actual is None and j.plan < today]


def normal_doer(name: str) -> str:
    return re.sub(r"\s+", " ", str(name or "")).strip().casefold()
