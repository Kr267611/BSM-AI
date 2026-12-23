"""Monday report: one saved summary per locked week. Built once for the whole company, right after the week is locked;
each person reads only their departments in it."""

import json
import time
from datetime import date, timedelta

from . import db, departments, dept_score as ds, fms_lock, fms_weak

SHOWN = 5  # systems, doers and late jobs written into the text to share

SCHEMA = """
CREATE TABLE IF NOT EXISTS dept_reports (week_start DATE PRIMARY KEY, data TEXT, created_at DOUBLE PRECISION);
"""


def init() -> None:
    db.APP_TABLES.add("dept_reports")
    with db.connection() as con:
        con.execute(SCHEMA)


def exists(week: date) -> bool:
    return bool(db.rows("SELECT 1 AS x FROM dept_reports WHERE week_start=%s", (week,)))


def build(week: date, new: set[str]) -> None:
    """Save the report of a locked week. Scores come from the locked rows; late jobs are those late right now.
    A saved report only gets the departments in `new`, locked since then; the others and its time stay as they are."""
    saved = db.rows("SELECT data FROM dept_reports WHERE week_start=%s", (week,))
    today, settings = departments._today(), departments.get_settings()
    rows, before = fms_lock.rows(week), fms_lock.locked(week - timedelta(days=7))
    names = {d["id"]: d["name"] for d in departments.list_departments() if not saved or d["id"] in new}
    systems = {r["id"]: r["name"] for r in db.rows("SELECT id, name FROM dept_systems")}
    late = {d: sorted(departments._late(d, today), key=lambda j: -j["delay_days"]) for d in names}
    score = ("planned", "done", "done_on_time", "late", "pending", "score_pct")

    def out(r: dict) -> dict:
        s = {k: r[k] for k in score}
        return {"department_id": r["department_id"], "department": names[r["department_id"]], "score": s,
                "grade": departments._graded(s, settings)}

    rows = [r for r in rows if r["department_id"] in names]
    depts = []
    for r in (r for r in rows if not r["system_id"] and not r["doer"]):
        prev = before.get((r["department_id"], "", ""))
        depts.append({**out(r), "id": r["department_id"], "name": names[r["department_id"]], "unread": r["unread"],
                      "prev": {k: prev[k] for k in score} if prev else None, "late_now": len(late[r["department_id"]])})
    old = json.loads(saved[0]["data"]) if saved else {"departments": [], "systems": [], "doers": [], "late": []}
    data = {
        "start": week.isoformat(), "end": (week + timedelta(days=6)).isoformat(),
        "departments": sorted(old["departments"] + depts, key=lambda d: d["score"]["score_pct"]),
        "systems": sorted(old["systems"] + [{**out(r), "system": systems.get(r["system_id"], "")}
                                            for r in rows if r["system_id"]],
                          key=lambda s: (s["score"]["score_pct"], -s["score"]["planned"])),
        "doers": sorted(old["doers"] + [{**out(r), "doer": r["doer"]} for r in rows if not r["system_id"]
                                        and ds.normal_doer(r["doer"]) and r["planned"] >= fms_weak.MIN_JOBS],
                        key=lambda x: (x["score"]["score_pct"], -x["score"]["planned"])),
        "late": old["late"] + [
            {"department_id": d, **{k: j[k] for k in ("department", "system", "stage", "row_key", "doer", "delay_days")}}
            for d, jobs in late.items() for j in jobs[:SHOWN]],
    }
    db.execute("INSERT INTO dept_reports VALUES (%s,%s,%s) ON CONFLICT (week_start) DO UPDATE SET data=EXCLUDED.data",
               (week, json.dumps(data), time.time()))


def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%b}"


def as_text(r: dict) -> str:
    """The report as a short message, weakest first."""
    out = [f"FMS report, {_day(r['start'])} to {_day(r['end'])}", "", "Departments (0 is best):"]
    for d in r["departments"]:
        prev = f", week before {d['prev']['score_pct']:.2f}" if d["prev"] and d["prev"]["score_pct"] is not None else ""
        out.append(f"- {d['name']}: {d['score']['score_pct']:.2f}{prev}, {d['late_now']} late now")
    for title, rows, name in (("Weakest systems:", r["systems"], "system"), ("Weakest doers:", r["doers"], "doer")):
        weak = [x for x in rows if x["score"]["score_pct"] < 0][:SHOWN]
        if weak:
            out += ["", title] + [f"- {x[name]} ({x['department']}): {x['score']['score_pct']:.2f}" for x in weak]
    if r["late"]:
        out += ["", "Late longest:"] + [f"- {j['system']}, {j['stage']}, {j['doer'].strip() or 'no doer'}: {j['delay_days']} "
                                        f"{'day' if j['delay_days'] == 1 else 'days'}" for j in r["late"][:SHOWN]]
    return "\n".join(out)


def read(week: str | None = None, only: set[str] | None = None) -> dict:
    """The saved weeks (newest first) and one report, limited to the departments in `only` (None = all)."""
    rows = db.rows("SELECT week_start FROM dept_reports ORDER BY week_start DESC")
    weeks = [r["week_start"].isoformat() for r in rows]
    want = date.fromisoformat(week).isoformat() if week else (weeks[0] if weeks else "")
    if want not in weeks:
        if week:
            raise KeyError("There is no report for this week")
        return {"weeks": weeks, "report": None, "text": ""}
    found = db.rows("SELECT data, created_at FROM dept_reports WHERE week_start=%s", (want,))[0]
    data = json.loads(found["data"])
    for part in ("departments", "systems", "doers", "late"):
        data[part] = [x for x in data[part] if only is None or x["department_id"] in only]
    data["late"].sort(key=lambda j: -j["delay_days"])
    return {"weeks": weeks, "report": {**data, "created_at": found["created_at"]}, "text": as_text(data) if data["departments"] else ""}
