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

from . import db, dept_score as ds, fms_check, fms_import, fms_layout, fms_skill, google_login, mcp_hub, mydrive, store
from .config import APP_TZ

log = logging.getLogger("bsm.departments")

WEEKS_KEPT = 8
SETTINGS_KEY = "dept_settings"
DEFAULT_SETTINGS = {"week_start": 0, "yellow": -10, "red": -25}
LAYOUT_CHANGED = "Layout badal gaya, dobara confirm karo"
SHEET_URL = "https://docs.google.com/spreadsheets/d/{}/edit"
ROLL_OUT = "Roll out"  # only systems with this status are read and scored
MAX_ROWS = 50_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS departments (id TEXT PRIMARY KEY, name TEXT NOT NULL, position INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS dept_systems (id TEXT PRIMARY KEY, department_id TEXT NOT NULL, name TEXT NOT NULL,
    kind TEXT NOT NULL, source TEXT NOT NULL DEFAULT 'shared', spreadsheet_id TEXT NOT NULL DEFAULT '',
    tab TEXT NOT NULL DEFAULT '', link TEXT NOT NULL DEFAULT '', layout TEXT NOT NULL DEFAULT '',
    added_by TEXT NOT NULL DEFAULT '', added_at DOUBLE PRECISION, last_read_at DOUBLE PRECISION,
    last_error TEXT NOT NULL DEFAULT '', unparsed INTEGER NOT NULL DEFAULT 0);
ALTER TABLE dept_systems ADD COLUMN IF NOT EXISTS format TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'Roll out';
CREATE TABLE IF NOT EXISTS dept_checks (id TEXT PRIMARY KEY, system_id TEXT, doer TEXT, sheet_id TEXT, tab TEXT,
    date_from DATE, date_to DATE, sheet TEXT, ours TEXT, match INTEGER, checked_by TEXT, checked_at DOUBLE PRECISION);
CREATE TABLE IF NOT EXISTS dept_doer_alias (department_id TEXT, alias TEXT, doer TEXT,
    PRIMARY KEY (department_id, alias));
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
    db.APP_TABLES.update({"departments", "dept_systems", "dept_checks", "dept_doer_alias"})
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
    for sys_ in db.rows("SELECT id FROM dept_systems WHERE department_id=%s", (dept_id,)):
        db.execute("DELETE FROM skills WHERE id=%s", (skill_id(sys_["id"]),))
        db.execute("DELETE FROM dept_checks WHERE system_id=%s", (sys_["id"],))
    db.execute("DELETE FROM dept_doer_alias WHERE department_id=%s", (dept_id,))
    db.execute("DELETE FROM dept_systems WHERE department_id=%s", (dept_id,))
    db.execute("DELETE FROM departments WHERE id=%s", (dept_id,))


def _system(system_id: str) -> dict:
    r = db.rows("SELECT * FROM dept_systems WHERE id=%s", (system_id,))
    if not r:
        raise KeyError("System nahi mila")
    return r[0]


def add_system(department_id: str, *, name: str, kind: str, added_by: str, source: str = "shared",
               spreadsheet_id: str = "", tab: str = "", link: str = "", layout: dict | None = None,
               format: str = "", status: str = ROLL_OUT) -> dict:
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
         "layout": json.dumps(layout) if layout else "", "added_by": added_by, "added_at": time.time(),
         "format": str(format or "").strip()[:40], "status": str(status or ROLL_OUT).strip()[:40]}
    db.execute("INSERT INTO dept_systems (id, department_id, name, kind, source, spreadsheet_id, tab, link, layout, "
               "added_by, added_at, format, status) VALUES (%(id)s,%(department_id)s,%(name)s,%(kind)s,%(source)s,"
               "%(spreadsheet_id)s,%(tab)s,%(link)s,%(layout)s,%(added_by)s,%(added_at)s,%(format)s,%(status)s)", s)
    return _system(s["id"])


def import_systems(rows: list[dict], added_by: str) -> dict:
    """Add or update systems by (department, system name), case-insensitive. Never deletes; a system that is
    already set up keeps its sheet and layout. Sheets not set up yet are stored as links until setup_system."""
    new = updated = 0
    skipped = []
    depts = {d["name"].strip().lower(): d for d in list_departments()}
    for i, r in enumerate(rows, start=2):
        dept, name = str(r.get("department") or "").strip(), str(r.get("system") or "").strip()
        if not name:
            skipped.append({"row": i, "reason": "System ka naam nahi"})
            continue
        if not dept:
            skipped.append({"row": i, "reason": "Department ka naam nahi"})
            continue
        d = depts.get(dept.lower()) or add_department(dept)
        depts[dept.lower()] = d
        fmt, link, status = (str(r.get(k) or "").strip() for k in ("format", "link", "status"))
        sid = fms_import.sheet_id(link) if fms_import.is_sheet_system(fmt) else ""
        cur = db.rows("SELECT * FROM dept_systems WHERE department_id=%s AND lower(name)=lower(%s)", (d["id"], name))
        if cur:
            c = cur[0]
            keep_sheet = c["kind"] == "fms" and c["layout"]
            db.execute("UPDATE dept_systems SET format=%s, status=%s, link=%s, spreadsheet_id=%s WHERE id=%s",
                       (fmt[:40], (status or ROLL_OUT)[:40], c["link"] if keep_sheet else link,
                        c["spreadsheet_id"] if keep_sheet else sid, c["id"]))
            updated += 1
            continue
        if not link:
            skipped.append({"row": i, "reason": "Link nahi"})
            continue
        add_system(d["id"], name=name, kind="link", added_by=added_by, spreadsheet_id=sid, link=link,
                   format=fmt, status=status or ROLL_OUT)
        new += 1
    return {"new": new, "updated": updated, "skipped": skipped}


async def setup_system(system_id: str, *, source: str, spreadsheet_id: str, tab: str, layout: dict) -> dict:
    """Confirm a sheet's layout for a system (imported or re-checked) and read it now."""
    s = _system(system_id)
    if source not in ("shared", "mine"):
        raise ValueError("source 'shared' ya 'mine' ho")
    if not (spreadsheet_id and layout and layout.get("stages")):
        raise ValueError("FMS ke liye sheet aur uske stages (preview se) chahiye")
    link = s["link"] if s["link"] and spreadsheet_id == s["spreadsheet_id"] else SHEET_URL.format(spreadsheet_id)
    db.execute("UPDATE dept_systems SET kind='fms', source=%s, spreadsheet_id=%s, tab=%s, link=%s, layout=%s, "
               "last_error='' WHERE id=%s", (source, spreadsheet_id, tab or "", link, json.dumps(layout), system_id))
    return await first_read(system_id)


async def first_read(system_id: str) -> dict:
    """Read a newly set-up FMS sheet: draft its skill, then score it."""
    s = _system(system_id)
    if s["kind"] != "fms" or not s["layout"]:
        return await refresh_system(system_id)
    try:
        values = await READER(s)
    except Exception:  # noqa: BLE001 - refresh_system reads again and records the error for the panel
        return await refresh_system(system_id)
    save_system_skill(system_id, values)
    return await refresh_system(system_id, values)


async def redraft_skill(system_id: str) -> dict:
    """Write the system's skill again from its sheet, replacing an edited copy (the admin asked for it)."""
    s = _system(system_id)
    if not s["layout"]:
        raise ValueError("Pehle is system ki sheet aur stages pakke karo")
    values = await READER(s)
    db.execute("UPDATE skills SET edited=0 WHERE id=%s", (skill_id(system_id),))
    return save_system_skill(system_id, values)


def skill_id(system_id: str) -> str:
    return f"sys-{system_id}"


def save_system_skill(system_id: str, values: list[list]) -> dict:
    """Draft the system's skill from its sheet; an admin-edited skill is left as it is."""
    s = _system(system_id)
    dept = _department(s["department_id"])["name"]
    sid = skill_id(system_id)
    content = fms_skill.draft(s["name"], dept, s["tab"], json.loads(s["layout"]), values)
    desc = f"{s['name']} ({dept}): stages, doers aur score kaise nikle"[:300]
    cur = db.rows("SELECT edited FROM skills WHERE id=%s", (sid,))
    if not cur:
        db.execute("INSERT INTO skills VALUES (%s,%s,%s,%s,NULL,0,'',0,%s)",
                   (sid, s["name"][:60], desc, content, time.time()))
    elif not cur[0]["edited"]:
        db.execute("UPDATE skills SET name=%s, description=%s, content=%s, updated_at=%s WHERE id=%s",
                   (s["name"][:60], desc, content, time.time(), sid))
    return store.get_skill(sid)


def remove_system(system_id: str) -> None:
    s = _system(system_id)
    db.execute("DELETE FROM warehouse.dept_stage_jobs WHERE system_id=%s", (system_id,))
    db.execute("DELETE FROM dept_checks WHERE system_id=%s", (system_id,))
    db.execute("DELETE FROM skills WHERE id=%s", (skill_id(system_id),))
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


async def refresh_system(system_id: str, values: list[list] | None = None) -> dict:
    s = _system(system_id)
    if s["kind"] != "fms" or not s["layout"] or s["status"] != ROLL_OUT:
        return {"ok": True, "skipped": True}
    try:
        if values is None:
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
        for s in db.rows("SELECT id FROM dept_systems WHERE kind='fms' AND layout<>'' AND status=%s "
                          "ORDER BY added_at", (ROLL_OUT,)):
            out[s["id"]] = await refresh_system(s["id"])
        return out


# ---- accuracy check against a doer's company scoring sheet ------------------------------

def _ours(s: dict) -> dict:
    return {"planned": s["planned"], "actual": s["done"], "late": s["late"], "on_time": s["done_on_time"],
            "pending": s["pending"], "score_pct": s["score_pct"]}


def _resolve_doer(sheet_id: str, doer: str) -> str:
    """The doer's name as the FMS sheets write it. A scoring sheet belongs to one doer, so once an admin has named
    the doer for a sheet it is remembered (dept_doer_alias, alias = the scoring sheet's id)."""
    doer = (doer or "").strip()
    if doer:
        return doer
    saved = db.rows("SELECT doer FROM dept_doer_alias WHERE alias=%s LIMIT 1", (sheet_id,))
    if not saved:
        raise ValueError("Doer ka naam do, jaise FMS sheet mein likha hai (pehli baar ke baad yaad rahega)")
    return saved[0]["doer"]


async def run_check(*, sheet_id: str, source: str, tab: str, doer: str, email: str) -> dict:
    """Compare a doer's scoring tab, system by system, with BSM AI's counts for the same doer and dates.
    A row matches only when Planned, Actual, Late, On time and Pending are all equal."""
    values = await READER({"spreadsheet_id": sheet_id, "tab": tab, "source": source, "added_by": email})
    sc = fms_check.read_scoring(values)
    doer = _resolve_doer(sheet_id, doer)
    by_name: dict[str, list[dict]] = {}
    for x in db.rows("SELECT * FROM dept_systems"):
        by_name.setdefault(fms_check.normal(x["name"]), []).append(x)
    now, out, depts = time.time(), [], set()
    for r in sc["rows"]:
        found = by_name.get(fms_check.normal(r["name"]), [])
        flag = r["flag"] or ("twice" if len(found) > 1 else "")
        system = found[0] if len(found) == 1 else None
        if system and not flag and _state(system) in ("setup_baaki", "sirf_link", "band"):
            flag = "setup"  # BSM AI does not read this system's sheet, so its zero counts would be a false mismatch
        sheet = {k: r[k] for k in (*fms_check.COUNTS, "scoring")}
        row = {"row": r["row"], "name": r["name"], "system_id": system["id"] if system else None,
               "system": system["name"] if system else None, "sheet": sheet, "ours": None, "match": None, "flag": flag}
        if system and not flag:
            jobs_ = jobs_in_range(system["department_id"], sc["date_from"], sc["date_to"], doer=doer,
                                  system=system["id"])
            ours = _ours(ds.score_range(jobs_, sc["date_from"], sc["date_to"]))
            match = all(ours[k] == sheet[k] for k in fms_check.COUNTS)
            row.update(ours=ours, match=match)
            depts.add(system["department_id"])
            db.execute("INSERT INTO dept_checks VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                       (_id(), system["id"], doer, sheet_id, tab or "", sc["date_from"], sc["date_to"],
                        json.dumps(sheet), json.dumps(ours), int(match), email, now))
        out.append(row)
    for d in depts:
        db.execute("INSERT INTO dept_doer_alias VALUES (%s,%s,%s) ON CONFLICT (department_id, alias) "
                   "DO UPDATE SET doer=EXCLUDED.doer", (d, sheet_id, doer))
    compared = [x for x in out if x["match"] is not None]
    return {"date_from": sc["date_from"].isoformat(), "date_to": sc["date_to"].isoformat(), "doer": doer,
            "rows": out, "matched": sum(1 for x in compared if x["match"]),
            "mismatched": sum(1 for x in compared if not x["match"])}


def last_checks() -> dict[str, dict]:
    rows = db.rows("SELECT DISTINCT ON (system_id) system_id, match, checked_at, doer, date_from, date_to "
                   "FROM dept_checks ORDER BY system_id, checked_at DESC")
    return {r["system_id"]: {"match": bool(r["match"]), "checked_at": r["checked_at"], "doer": r["doer"],
                             "date_from": r["date_from"].isoformat(), "date_to": r["date_to"].isoformat()}
            for r in rows}


def check_jobs(system_id: str, doer: str, start: date, end: date, today: date | None = None) -> list[dict]:
    """BSM AI's stage-jobs behind one accuracy-check cell, to compare with the sheet by hand."""
    today = today or _today()
    s = _system(system_id)
    want = ds.normal_doer(doer) if doer else None
    rows = db.rows("SELECT j.*, s.spreadsheet_id, s.tab FROM warehouse.dept_stage_jobs j "
                   "JOIN dept_systems s ON s.id = j.system_id WHERE j.system_id=%s AND j.plan_date BETWEEN %s AND %s "
                   "ORDER BY j.row_no, j.stage", (s["id"], start, end))
    return [_job_out(r, today) for r in rows if not want or ds.normal_doer(r["doer"]) == want]


# ---- the FMS panel's list -----------------------------------------------------------------

STATES = ("juda", "setup_baaki", "sheet_nahi_khuli", "layout_badla", "sirf_link", "band")


def _state(s: dict) -> str:
    if s["status"] != ROLL_OUT:
        return "band"
    if s["kind"] != "fms" or not s["layout"]:
        return "setup_baaki" if s["spreadsheet_id"] else "sirf_link"
    if s["last_error"]:
        return "layout_badla" if s["last_error"] == LAYOUT_CHANGED else "sheet_nahi_khuli"
    return "juda"


def panel() -> dict:
    """Every department's systems with where each one stands, its skill and its last accuracy check."""
    checks = last_checks()
    skills = {r["id"] for r in db.rows("SELECT id FROM skills WHERE id LIKE 'sys-%%'")}
    systems = db.rows("SELECT * FROM dept_systems ORDER BY added_at")
    out = []
    for d in list_departments():
        mine = []
        for x in (x for x in systems if x["department_id"] == d["id"]):
            mine.append({"id": x["id"], "name": x["name"], "format": x["format"], "status": x["status"],
                         "state": _state(x), "kind": x["kind"], "link": x["link"], "tab": x["tab"],
                         "source": x["source"], "spreadsheet_id": x["spreadsheet_id"],
                         "last_read_at": x["last_read_at"], "last_error": x["last_error"],
                         "skill_id": skill_id(x["id"]) if skill_id(x["id"]) in skills else None,
                         "check": checks.get(x["id"])})
        counts = {k: sum(1 for x in mine if x["state"] == k) for k in STATES}
        out.append({"id": d["id"], "name": d["name"], "counts": counts, "systems": mine,
                    "match": sum(1 for x in mine if x["check"] and x["check"]["match"]),
                    "mismatch": sum(1 for x in mine if x["check"] and not x["check"]["match"])})
    return {"departments": out}


# ---- scores ------------------------------------------------------------------------------

def _load_jobs(dept_id: str) -> list[ds.StageJob]:
    """Stage-jobs of a department; StageJob.system holds the system id."""
    rows = db.rows("SELECT * FROM warehouse.dept_stage_jobs WHERE department_id=%s ORDER BY system_id, row_no",
                   (dept_id,))
    return [ds.StageJob(system=r["system_id"], row_no=r["row_no"], row_key=r["row_key"], stage=r["stage"],
                        doer=r["doer"], plan=r["plan_date"], actual=r["actual_date"]) for r in rows]


def jobs_in_range(dept_id: str, start: date, end: date, doer: str | None = None,
                  system: str | None = None) -> list[ds.StageJob]:
    """A department's stage-jobs planned from start to end (both included), optionally one doer / one system id."""
    want = ds.normal_doer(doer) if doer else None
    return [j for j in _load_jobs(dept_id) if start <= j.plan <= end
            and (not want or ds.normal_doer(j.doer) == want) and (not system or j.system == system)]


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
