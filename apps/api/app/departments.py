"""Departments page: each department's systems (FMS sheets), read after every Drive sync into two warehouse
tables the page and the chat both use:
  warehouse.dept_stage_jobs     one row per FMS row x stage with a Plan date
  warehouse.dept_weekly_scores  MIS score per week for each department, system and doer (last WEEKS_KEPT weeks)
Read only: nothing here writes to a sheet. Who may see it is checked by the API and the SQL tool (admins only).
"""

import asyncio
import json
import logging
import re
import time
import uuid
from dataclasses import asdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from . import db, dept_score as ds, fms_layout, google_login, mcp_hub, mydrive, store
from .config import APP_TZ

log = logging.getLogger("bsm.departments")

WEEKS_KEPT = 8
SETTINGS_KEY = "dept_settings"
DEFAULT_SETTINGS = {"week_start": 0, "yellow": -10, "red": -25}
LAYOUT_CHANGED = "Layout badal gaya, dobara confirm karo"
SHEET_URL = "https://docs.google.com/spreadsheets/d/{}/edit"
MAX_ROWS = 50_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS departments (id TEXT PRIMARY KEY, name TEXT NOT NULL, position INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS dept_systems (id TEXT PRIMARY KEY, department_id TEXT NOT NULL, name TEXT NOT NULL,
    kind TEXT NOT NULL, source TEXT NOT NULL DEFAULT 'shared', spreadsheet_id TEXT NOT NULL DEFAULT '',
    tab TEXT NOT NULL DEFAULT '', link TEXT NOT NULL DEFAULT '', layout TEXT NOT NULL DEFAULT '',
    added_by TEXT NOT NULL DEFAULT '', added_at DOUBLE PRECISION, last_read_at DOUBLE PRECISION,
    last_error TEXT NOT NULL DEFAULT '', unparsed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS warehouse.dept_stage_jobs (system_id TEXT, department_id TEXT, department TEXT,
    system TEXT, row_no INTEGER, row_key TEXT, stage TEXT, doer TEXT, plan_date DATE, actual_date DATE);
CREATE INDEX IF NOT EXISTS dept_stage_jobs_dept_idx ON warehouse.dept_stage_jobs (department_id);
CREATE TABLE IF NOT EXISTS warehouse.dept_weekly_scores (week_start DATE, department_id TEXT, department TEXT,
    system_id TEXT, system TEXT, doer TEXT, planned INTEGER, done INTEGER, done_on_time INTEGER,
    late INTEGER, pending INTEGER, score_pct DOUBLE PRECISION);
ALTER TABLE warehouse.dept_weekly_scores ADD COLUMN IF NOT EXISTS late INTEGER,
    ADD COLUMN IF NOT EXISTS pending INTEGER, ADD COLUMN IF NOT EXISTS score_pct DOUBLE PRECISION,
    DROP COLUMN IF EXISTS not_done_pct, DROP COLUMN IF EXISTS not_on_time_pct;
CREATE INDEX IF NOT EXISTS dept_weekly_scores_dept_idx ON warehouse.dept_weekly_scores (department_id, week_start);
COMMENT ON TABLE warehouse.dept_stage_jobs IS 'FMS stage-jobs per department (one row per sheet row x stage with a Plan date). Admins only.';
COMMENT ON TABLE warehouse.dept_weekly_scores IS 'Weekly MIS score: score_pct = -(pending + late/2) / planned x 100. system_id='''' and doer='''' = department total; doer='''' = system total; system_id='''' with a doer = that doer across the department. Admins only.';
"""

_lock = asyncio.Lock()


def init() -> None:
    db.APP_TABLES.update({"departments", "dept_systems"})
    with db.connection() as con:
        con.execute("CREATE SCHEMA IF NOT EXISTS warehouse")
        con.execute(SCHEMA)


def _id() -> str:
    return uuid.uuid4().hex[:12]


def _today() -> date:
    return datetime.now(ZoneInfo(APP_TZ)).date()


# ---- settings ------------------------------------------------------------------

def get_settings() -> dict:
    return {**DEFAULT_SETTINGS, **store.get_setting(SETTINGS_KEY, {})}


def save_settings(values: dict) -> dict:
    s = {"week_start": int(values.get("week_start", 0)), "yellow": float(values.get("yellow", -10)),
         "red": float(values.get("red", -25))}
    if not 0 <= s["week_start"] <= 6:
        raise ValueError("Hafte ka pehla din 0 (Somvar) se 6 (Ravivar) tak ho sakta hai.")
    if not s["red"] < s["yellow"] <= 0:
        raise ValueError("Seema aisi ho: 0 >= peela > laal (jaise -10 aur -25).")
    s["yellow"], s["red"] = (int(v) if float(v).is_integer() else v for v in (s["yellow"], s["red"]))
    store.set_setting(SETTINGS_KEY, s)
    return s


# ---- departments and systems ---------------------------------------------------------

def list_departments() -> list[dict]:
    return db.rows("SELECT * FROM departments ORDER BY position, name")


def _department(dept_id: str) -> dict:
    r = db.rows("SELECT * FROM departments WHERE id=%s", (dept_id,))
    if not r:
        raise KeyError("Department nahi mila")
    return r[0]


def add_department(name: str) -> dict:
    name = str(name or "").strip()
    if not name:
        raise ValueError("Department ka naam do")
    if any(d["name"].lower() == name.lower() for d in list_departments()):
        raise ValueError(f"'{name}' department pehle se hai")
    pos = (db.rows("SELECT COALESCE(MAX(position), -1) + 1 AS p FROM departments")[0]["p"])
    d = {"id": _id(), "name": name, "position": pos}
    db.execute("INSERT INTO departments VALUES (%s,%s,%s)", (d["id"], d["name"], d["position"]))
    return d


def update_department(dept_id: str, name: str | None = None, position: int | None = None) -> dict:
    d = _department(dept_id)
    if name is not None:
        name = name.strip()
        if not name:
            raise ValueError("Department ka naam do")
        db.execute("UPDATE departments SET name=%s WHERE id=%s", (name, dept_id))
        db.execute("UPDATE warehouse.dept_stage_jobs SET department=%s WHERE department_id=%s", (name, dept_id))
        db.execute("UPDATE warehouse.dept_weekly_scores SET department=%s WHERE department_id=%s", (name, dept_id))
    if position is not None:
        db.execute("UPDATE departments SET position=%s WHERE id=%s", (int(position), dept_id))
    return {**d, **_department(dept_id)}


def delete_department(dept_id: str) -> None:
    _department(dept_id)
    db.execute("DELETE FROM warehouse.dept_stage_jobs WHERE department_id=%s", (dept_id,))
    db.execute("DELETE FROM warehouse.dept_weekly_scores WHERE department_id=%s", (dept_id,))
    db.execute("DELETE FROM dept_systems WHERE department_id=%s", (dept_id,))
    db.execute("DELETE FROM departments WHERE id=%s", (dept_id,))


def _system(system_id: str) -> dict:
    r = db.rows("SELECT * FROM dept_systems WHERE id=%s", (system_id,))
    if not r:
        raise KeyError("System nahi mila")
    return r[0]


def add_system(department_id: str, *, name: str, kind: str, added_by: str, source: str = "shared",
               spreadsheet_id: str = "", tab: str = "", link: str = "", layout: dict | None = None) -> dict:
    try:
        _department(department_id)
    except KeyError as e:
        raise ValueError(str(e)) from e
    name = str(name or "").strip()
    if not name:
        raise ValueError("System ka naam do")
    if kind not in ("fms", "link"):
        raise ValueError("kind 'fms' ya 'link' ho")
    if source not in ("shared", "mine"):
        raise ValueError("source 'shared' ya 'mine' ho")
    if kind == "fms" and not (spreadsheet_id and layout and layout.get("stages")):
        raise ValueError("FMS ke liye sheet aur uske stages (preview se) chahiye")
    if kind == "link" and not (link or spreadsheet_id):
        raise ValueError("Link do")
    s = {"id": _id(), "department_id": department_id, "name": name, "kind": kind, "source": source,
         "spreadsheet_id": spreadsheet_id, "tab": tab or "", "link": link or (SHEET_URL.format(spreadsheet_id) if spreadsheet_id else ""),
         "layout": json.dumps(layout) if layout else "", "added_by": added_by, "added_at": time.time()}
    db.execute("INSERT INTO dept_systems (id, department_id, name, kind, source, spreadsheet_id, tab, link, layout, "
               "added_by, added_at) VALUES (%(id)s,%(department_id)s,%(name)s,%(kind)s,%(source)s,%(spreadsheet_id)s,"
               "%(tab)s,%(link)s,%(layout)s,%(added_by)s,%(added_at)s)", s)
    return _system(s["id"])


def remove_system(system_id: str) -> None:
    s = _system(system_id)
    db.execute("DELETE FROM warehouse.dept_stage_jobs WHERE system_id=%s", (system_id,))
    db.execute("DELETE FROM dept_systems WHERE id=%s", (system_id,))
    recompute(s["department_id"])


# ---- reading sheets -------------------------------------------------------------------

async def _read(system: dict) -> list[list]:
    """The whole tab as a grid. Shared-folder sheets via the folder's service account (raw values: dates as
    serial numbers); sheets from someone's own Drive via the Google login of the admin who added them."""
    sid, tab = system["spreadsheet_id"], system.get("tab") or ""
    if system.get("source") == "mine":
        token = google_login.CURRENT_USER.set(system.get("added_by") or "")
        try:
            _, _, values = await asyncio.to_thread(mydrive._sheet_values, sid, tab)
        finally:
            google_login.CURRENT_USER.reset(token)
        return values
    args = {"spreadsheet_id": sid, "header_row": 1, "max_rows": MAX_ROWS, "raw": True}
    if tab:
        args["tab"] = tab
    data = await mcp_hub.call("gdrive", "sheet_read", args, timeout=120)
    first = ["" if re.fullmatch(r"Column \d+", str(c)) else c for c in data.get("columns", [])]
    return [first, *data.get("rows", [])]


READER = _read  # tests replace this


def _job_json(j: ds.StageJob) -> dict:
    d = asdict(j)
    return {**d, "plan": j.plan.isoformat(), "actual": j.actual.isoformat() if j.actual else None}


async def preview(spreadsheet_id: str, tab: str, source: str, email: str) -> dict:
    """What BSM AI finds in a sheet, for the admin to confirm before saving. ValueError when no stages."""
    values = await READER({"spreadsheet_id": spreadsheet_id, "tab": tab, "source": source, "added_by": email})
    layout = fms_layout.detect(values)
    jobs, unparsed = fms_layout.extract(values, layout, "")
    return {"layout": layout, "stages": layout["stages"], "header": [str(c) for c in values[layout["header_row"] - 1]],
            "sample": [_job_json(j) for j in jobs[:5]], "jobs": len(jobs), "unparsed": unparsed, "rows": len(values)}


def _write_jobs(system: dict, department: str, jobs: list[ds.StageJob]) -> None:
    with db.connection() as con, con.transaction():
        con.execute("DELETE FROM warehouse.dept_stage_jobs WHERE system_id=%s", (system["id"],))
        with con.cursor() as cur:
            cur.executemany(
                "INSERT INTO warehouse.dept_stage_jobs VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                [(system["id"], system["department_id"], department, system["name"], j.row_no, j.row_key, j.stage,
                  j.doer, j.plan, j.actual) for j in jobs])


async def refresh_system(system_id: str) -> dict:
    s = _system(system_id)
    if s["kind"] != "fms":
        return {"ok": True, "skipped": True}
    try:
        values = await READER(s)
        layout = json.loads(s["layout"])
        if not fms_layout.check(values, layout):
            raise LookupError(LAYOUT_CHANGED)
        jobs, unparsed = fms_layout.extract(values, layout, s["name"])
        _write_jobs(s, _department(s["department_id"])["name"], jobs)
    except Exception as e:
        msg = str(e) if isinstance(e, (LookupError, ValueError)) or type(e).__name__ == "ToolInputError" \
            else f"Sheet nahi padh paaye: {e}"
        if not isinstance(e, (LookupError, ValueError)) and type(e).__name__ != "ToolInputError":
            log.warning("Department system %s read failed: %s", system_id, e)
        db.execute("UPDATE dept_systems SET last_error=%s WHERE id=%s", (msg[:300], system_id))
        return {"ok": False, "error": msg[:300]}
    db.execute("UPDATE dept_systems SET last_error='', last_read_at=%s, unparsed=%s WHERE id=%s",
               (time.time(), unparsed, system_id))
    recompute(s["department_id"])
    return {"ok": True, "jobs": len(jobs), "unparsed": unparsed}


async def refresh_all() -> dict:
    async with _lock:
        out = {}
        for s in db.rows("SELECT id FROM dept_systems WHERE kind='fms' ORDER BY added_at"):
            out[s["id"]] = await refresh_system(s["id"])
        return out


# ---- scores ------------------------------------------------------------------------------

def _load_jobs(dept_id: str) -> list[ds.StageJob]:
    """Stage-jobs of a department; StageJob.system holds the system id."""
    rows = db.rows("SELECT * FROM warehouse.dept_stage_jobs WHERE department_id=%s ORDER BY system_id, row_no",
                   (dept_id,))
    return [ds.StageJob(system=r["system_id"], row_no=r["row_no"], row_key=r["row_key"], stage=r["stage"],
                        doer=r["doer"], plan=r["plan_date"], actual=r["actual_date"]) for r in rows]


def _weeks(today: date | None = None) -> list[date]:
    cur = ds.week_start(today or _today(), get_settings()["week_start"])
    return [cur - timedelta(days=7 * i) for i in range(WEEKS_KEPT)]


def recompute(dept_id: str) -> None:
    d = _department(dept_id)
    jobs = _load_jobs(dept_id)
    names = {r["id"]: r["name"] for r in db.rows("SELECT id, name FROM dept_systems WHERE department_id=%s", (dept_id,))}
    shown: dict[str, str] = {}
    for j in jobs:
        shown.setdefault(ds.normal_doer(j.doer), j.doer)
    rows = []
    for week in _weeks():
        def add(system_id, doer, s):
            rows.append((week, dept_id, d["name"], system_id, names.get(system_id, ""), doer, s["planned"], s["done"],
                         s["done_on_time"], s["late"], s["pending"], s["score_pct"]))
        add("", "", ds.score(jobs, week))
        for sid, s in ds.scores_by(jobs, week, key=lambda j: j.system).items():
            if s["planned"]:
                add(sid, "", s)
        for key, s in ds.scores_by(jobs, week, key=lambda j: ds.normal_doer(j.doer)).items():
            if s["planned"]:
                add("", shown[key], s)
    with db.connection() as con, con.transaction():
        con.execute("DELETE FROM warehouse.dept_weekly_scores WHERE department_id=%s", (dept_id,))
        with con.cursor() as cur:
            cur.executemany("INSERT INTO warehouse.dept_weekly_scores (week_start, department_id, department, "
                            "system_id, system, doer, planned, done, done_on_time, late, pending, score_pct) "
                            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", rows)


def _score_row(r: dict | None) -> dict:
    keys = ("planned", "done", "done_on_time", "late", "pending", "score_pct")
    if not r:
        return {"planned": 0, "done": 0, "done_on_time": 0, "late": 0, "pending": 0, "score_pct": None}
    return {k: r[k] for k in keys}


def _scores(dept_id: str, system_id: str = "", doer: str = "") -> dict[date, dict]:
    rows = db.rows("SELECT * FROM warehouse.dept_weekly_scores WHERE department_id=%s AND system_id=%s AND doer=%s",
                   (dept_id, system_id, doer))
    return {r["week_start"]: _score_row(r) for r in rows}


def _headline(week: str | date | None, today: date) -> date:
    first = get_settings()["week_start"]
    if week:
        return ds.week_start(date.fromisoformat(str(week)) if isinstance(week, str) else week, first)
    return ds.week_start(today, first) - timedelta(days=7)  # last full week


def _late(dept_id: str | None, today: date) -> list[dict]:
    where, args = ("department_id=%s AND ", (dept_id, today)) if dept_id else ("", (today,))
    rows = db.rows("SELECT j.*, s.spreadsheet_id, s.tab FROM warehouse.dept_stage_jobs j "
                   "JOIN dept_systems s ON s.id = j.system_id "
                   f"WHERE {where.replace('department_id', 'j.department_id')}j.actual_date IS NULL AND j.plan_date < %s",
                   args)
    return [_job_out(r, today) for r in rows]


def _job_out(r: dict, today: date) -> dict:
    end = r["actual_date"] or today
    return {"department": r["department"], "system_id": r["system_id"], "system": r["system"], "row_no": r["row_no"],
            "row_key": r["row_key"], "stage": r["stage"], "doer": r["doer"], "plan": r["plan_date"].isoformat(),
            "actual": r["actual_date"].isoformat() if r["actual_date"] else None,
            "delay_days": max(0, (end - r["plan_date"]).days),
            "on_time": r["actual_date"] is not None and r["actual_date"] <= r["plan_date"],
            "tab": r.get("tab") or "", "link": SHEET_URL.format(r["spreadsheet_id"]) if r.get("spreadsheet_id") else ""}


def _graded(s: dict, settings: dict) -> list[str]:
    return list(ds.grade(s, settings["yellow"], settings["red"]))


def overview(week: str | None = None, today: date | None = None) -> dict:
    today = today or _today()
    settings = get_settings()
    head = _headline(week, today)
    cards = []
    late_all = _late(None, today)
    systems = db.rows("SELECT department_id, kind, last_error FROM dept_systems")
    for d in list_departments():
        by_week = _scores(d["id"])
        this, prev = by_week.get(head, _score_row(None)), by_week.get(head - timedelta(days=7), _score_row(None))
        mine = [s for s in systems if s["department_id"] == d["id"]]
        cards.append({
            "id": d["id"], "name": d["name"], "score": this, "grade": _graded(this, settings),
            "trend": ds.trend(this, prev), "prev": prev,
            "history": [{"week": (head - timedelta(days=7 * i)).isoformat(),
                         "score": ds.headline(by_week.get(head - timedelta(days=7 * i), {}))} for i in range(3, -1, -1)],
            "late_now": sum(1 for j in late_all if j["department"] == d["name"]),
            "systems": len(mine), "scored_systems": sum(1 for s in mine if s["kind"] == "fms"),
            "errors": sum(1 for s in mine if s["last_error"]),
        })
    scored = [c for c in cards if ds.headline(c["score"]) is not None]
    drops = [(ds.headline(c["prev"]) - ds.headline(c["score"]), c) for c in scored if ds.headline(c["prev"]) is not None]
    drop = max(drops, key=lambda x: x[0], default=None)
    return {
        "week": head.isoformat(), "current_week": ds.week_start(today, settings["week_start"]).isoformat(),
        "today": today.isoformat(), "settings": settings, "departments": cards,
        "summary": {
            "worst": [{"id": c["id"], "name": c["name"], "score": ds.headline(c["score"])}
                      for c in sorted(scored, key=lambda c: ds.headline(c["score"]))[:3]],
            "stuck": sorted(late_all, key=lambda j: -j["delay_days"])[:5],
            "biggest_drop": ({"id": drop[1]["id"], "name": drop[1]["name"], "points": round(drop[0], 2)}
                             if drop and drop[0] > 0 else None),
        },
    }


def department_detail(dept_id: str, week: str | None = None, today: date | None = None) -> dict:
    today = today or _today()
    settings = get_settings()
    d = _department(dept_id)
    head = _headline(week, today)
    score = _scores(dept_id).get(head, _score_row(None))
    rows = db.rows("SELECT * FROM warehouse.dept_weekly_scores WHERE department_id=%s AND week_start=%s "
                   "AND system_id='' AND doer<>''", (dept_id, head))
    doers = sorted(({"doer": r["doer"], **_score_row(r), "grade": _graded(_score_row(r), settings)} for r in rows),
                   key=lambda x: (ds.headline(x) if ds.headline(x) is not None else 1, x["doer"]))
    late = _late(dept_id, today)
    systems = []
    for s in db.rows("SELECT * FROM dept_systems WHERE department_id=%s ORDER BY added_at", (dept_id,)):
        sc = _scores(dept_id, system_id=s["id"]).get(head, _score_row(None))
        systems.append({"id": s["id"], "name": s["name"], "kind": s["kind"], "source": s["source"], "link": s["link"],
                        "tab": s["tab"], "score": sc, "grade": _graded(sc, settings),
                        "late_now": sum(1 for j in late if j["system_id"] == s["id"]),
                        "last_read_at": s["last_read_at"], "last_error": s["last_error"], "unparsed": s["unparsed"],
                        "stages": len(json.loads(s["layout"])["stages"]) if s["layout"] else 0})
    return {"id": d["id"], "name": d["name"], "week": head.isoformat(), "score": score,
            "grade": _graded(score, settings), "doers": doers, "systems": systems, "late_now": len(late)}


def jobs(dept_id: str, system_id: str | None = None, doer: str | None = None, week: str | date | None = None,
         late: bool = False, today: date | None = None) -> list[dict]:
    today = today or _today()
    _department(dept_id)
    rows = db.rows("SELECT j.*, s.spreadsheet_id, s.tab FROM warehouse.dept_stage_jobs j "
                   "JOIN dept_systems s ON s.id = j.system_id WHERE j.department_id=%s", (dept_id,))
    start = (date.fromisoformat(week) if isinstance(week, str) else week) if week else None
    want = ds.normal_doer(doer) if doer else None
    out = []
    for r in rows:
        if system_id and r["system_id"] != system_id:
            continue
        if want and ds.normal_doer(r["doer"]) != want:
            continue
        if start and not start <= r["plan_date"] < start + timedelta(days=7):
            continue
        if late and not (r["actual_date"] is None and r["plan_date"] < today):
            continue
        out.append(_job_out(r, today))
    return sorted(out, key=lambda j: (-j["delay_days"], j["system"], j["row_no"], j["stage"]))
