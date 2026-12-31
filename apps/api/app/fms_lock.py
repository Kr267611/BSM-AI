"""Locked weeks: a week's scores saved once, soon after the week ends, and never changed again.

The live scores (departments.recompute) follow the sheet: an Actual date typed in later improves its old week when the work was
done inside that week, and a row changed or removed changes it too. The locked copy keeps what the panel showed at week close.
Only the last full week is ever locked; making up older weeks later would pass today's numbers off as old ones.
"""

import time
from datetime import date, datetime, timedelta

from . import db, dept_score as ds, fms_people

LOCK_HOUR = 10  # on the first day of the next week: the last day's entries can still be filled in before this
LOCK_DAYS = 2   # and only on the first two days: a score taken later is not the one at week close
SHIFT = 3       # days a locked week may start before or after a week and still be the same one (another first weekday)

SCHEMA = """
CREATE TABLE IF NOT EXISTS dept_locked_scores (week_start DATE, department_id TEXT, system_id TEXT, doer TEXT,
    planned INTEGER, done INTEGER, done_on_time INTEGER, late INTEGER, pending INTEGER, score_pct DOUBLE PRECISION,
    unread INTEGER NOT NULL DEFAULT 0, locked_at DOUBLE PRECISION,
    PRIMARY KEY (week_start, department_id, system_id, doer));
"""
_KEYS = ("planned", "done", "done_on_time", "late", "pending", "score_pct", "unread", "locked_at")


def due_week(now: datetime, first_weekday: int) -> date | None:
    """The week that may be locked at `now`, or None: its last entries may still come in, or it is too late."""
    this_week = ds.week_start(now.date(), first_weekday)
    if (now.date() == this_week and now.hour < LOCK_HOUR) or (now.date() - this_week).days >= LOCK_DAYS:
        return None
    return this_week - timedelta(days=7)


def lock(week: date, status: str) -> set[str]:
    """Save the scores of `week` for every department that has none saved and had jobs. Returns the ids of those saved.
    `unread`: systems with this `status` whose sheet could not be read at that moment (their jobs are from the last good
    read). Nothing is saved when nearly the same days are locked already, under another first day of the week."""
    if near(week) != week:
        return set()
    with db.connection() as con, con.transaction():
        done = con.execute(
            """INSERT INTO dept_locked_scores
               SELECT w.week_start, w.department_id, w.system_id, w.doer, w.planned, w.done, w.done_on_time, w.late,
                      w.pending, w.score_pct,
                      (SELECT COUNT(*) FROM dept_systems s WHERE s.department_id = w.department_id AND s.last_error <> ''
                       AND s.status = %s AND s.kind = 'fms' AND s.layout <> ''), %s
               FROM warehouse.dept_weekly_scores w
               WHERE w.week_start = %s
                 AND EXISTS (SELECT 1 FROM warehouse.dept_weekly_scores t WHERE t.week_start = w.week_start
                             AND t.department_id = w.department_id AND t.system_id = '' AND t.doer = '' AND t.planned > 0)
                 AND NOT EXISTS (SELECT 1 FROM dept_locked_scores l WHERE l.week_start = w.week_start
                                 AND l.department_id = w.department_id)
               RETURNING department_id""", (status, time.time(), week)).fetchall()
    return {r["department_id"] if isinstance(r, dict) else r[0] for r in done}


def near(week: date) -> date:
    """The start of the locked week that is `week`, or nearly so because the first weekday was another one then."""
    r = db.rows("SELECT week_start FROM dept_locked_scores WHERE week_start BETWEEN %s AND %s "
                "ORDER BY abs(week_start - %s) LIMIT 1", (week - timedelta(days=SHIFT), week + timedelta(days=SHIFT), week))
    return r[0]["week_start"] if r else week


def rows(week: date) -> list[dict]:
    """The saved scores of a week. A person locked under several names has one score here: the counts together (fms_people)."""
    names, out = fms_people.joined(), {}
    for r in db.rows("SELECT * FROM dept_locked_scores WHERE week_start=%s", (week,)):
        doer = names.get((r["department_id"], ds.normal_doer(r["doer"])), r["doer"])
        k = (r["department_id"], r["system_id"], ds.normal_doer(doer))
        if one := out.get(k):
            one.update({c: one[c] + r[c] for c in ("planned", "done", "done_on_time", "late", "pending")})
            one["score_pct"] = ds.company_score(one["planned"], one["done"], one["done_on_time"])
        else:
            out[k] = {**r, "doer": doer}
    return list(out.values())


def locked(week: date) -> dict[tuple[str, str, str], dict]:
    """The saved scores of a week by (department id, system id, doer as dept_score.normal_doer). "" = total.
    `from`: the first day of the locked week when it is not `week` itself, else ""."""
    start = near(week)
    return {(r["department_id"], r["system_id"], ds.normal_doer(r["doer"])):
            {**{k: r[k] for k in _KEYS}, "from": start.isoformat() if start != week else ""} for r in rows(start)}


def forget(dept_id: str) -> None:
    db.execute("DELETE FROM dept_locked_scores WHERE department_id=%s", (dept_id,))
