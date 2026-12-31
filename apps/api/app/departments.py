"""Departments page: each department's systems (FMS sheets), read after every Drive sync into two warehouse
tables the page and the chat both use:
  warehouse.dept_stage_jobs     one row per FMS row x stage with a Plan date
  warehouse.dept_weekly_scores  MIS score per week for each department, system and doer (last WEEKS_KEPT weeks)
Read only: nothing here writes to a sheet. Who may see it is checked by the API, the database logins of the SQL tool
(closed_tables) and the chat tools.
"""

import asyncio
import hashlib
import json
import logging
import re
import time
import uuid
from collections import Counter
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta
from itertools import groupby
from zoneinfo import ZoneInfo

from psycopg.rows import tuple_row

from . import access, db, dept_score as ds, fms_check, fms_feeder, fms_weak, fms_import, fms_layout, fms_lock, fms_master, fms_match, fms_method, fms_people, fms_questions, fms_skill, fms_tabs, google_login, mcp_hub, mydrive, store
from .config import APP_TZ

log = logging.getLogger("bsm.departments")

WEEKS_KEPT = 8
SKILL_PREFIX = "sys-"  # a system's own skill: this + the system id
SETTINGS_KEY = "dept_settings"
DEFAULT_SETTINGS = {"week_start": 0, "yellow": -10, "red": -25}
LAYOUT_CHANGED = "The layout changed; please confirm again"
LOGIN_LOST = ("The Google login that opens this sheet has ended. The person who connected it needs to sign in to BSM AI "
              "with Google again; BSM AI then reads the sheet by itself.")
AI_HINT = " Look up the id with drive_list."  # mcp_servers/gdrive.py says it to the AI; the panel's readers have no such tool
SHEET_URL = "https://docs.google.com/spreadsheets/d/{}/edit"
ROLL_OUT = "Roll out"  # only systems with this status are read and scored
MAX_ROWS = 50_000
HEAD_ROWS = 40       # rows read from the top of every tab when looking for a tab or its headings
TABS_PER_CALL = 25   # tabs in one request to Google
MASTER_KEY = "fms_master"            # the company's system list sheet (settings table)
MASTER_TAB = "System Details"
GOOGLE_WAIT = 20      # seconds to wait when Google says BSM AI reads too fast (it allows about 60 reads a minute)
GOOGLE_TRIES = 4      # how often to wait for one system
METHODS_PER_SYNC = 10                # systems whose rules and formulas are looked at after each background sync
METHOD_AGE = 24 * 3600               # seconds until they are looked at again
AUTODETECT_PER_SYNC = 10             # sheets looked through for stages, connected, and gone over for tabs in each background sync

SCHEMA = """
CREATE TABLE IF NOT EXISTS departments (id TEXT PRIMARY KEY, name TEXT NOT NULL, position INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS dept_systems (id TEXT PRIMARY KEY, department_id TEXT NOT NULL, name TEXT NOT NULL,
    kind TEXT NOT NULL, source TEXT NOT NULL DEFAULT 'shared', spreadsheet_id TEXT NOT NULL DEFAULT '',
    tab TEXT NOT NULL DEFAULT '', link TEXT NOT NULL DEFAULT '', layout TEXT NOT NULL DEFAULT '',
    added_by TEXT NOT NULL DEFAULT '', added_at DOUBLE PRECISION, last_read_at DOUBLE PRECISION,
    last_error TEXT NOT NULL DEFAULT '', unparsed INTEGER NOT NULL DEFAULT 0);
ALTER TABLE dept_systems ADD COLUMN IF NOT EXISTS format TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'Roll out';
ALTER TABLE dept_systems ADD COLUMN IF NOT EXISTS pc TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS hod TEXT NOT NULL DEFAULT '', ADD COLUMN IF NOT EXISTS owner TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS links TEXT NOT NULL DEFAULT '[]',
    ADD COLUMN IF NOT EXISTS from_master INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS in_master INTEGER NOT NULL DEFAULT 1,
    ADD COLUMN IF NOT EXISTS proposal TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS health TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS tabs TEXT NOT NULL DEFAULT '';
CREATE TABLE IF NOT EXISTS dept_methods (system_id TEXT PRIMARY KEY, about TEXT NOT NULL DEFAULT '', sheet TEXT NOT NULL DEFAULT '',
    extra TEXT NOT NULL DEFAULT '', extra_at DOUBLE PRECISION);
ALTER TABLE dept_methods ADD COLUMN IF NOT EXISTS cols TEXT NOT NULL DEFAULT '';
ALTER TABLE dept_methods ADD COLUMN IF NOT EXISTS match TEXT NOT NULL DEFAULT '';
ALTER TABLE dept_methods ADD COLUMN IF NOT EXISTS match_of TEXT NOT NULL DEFAULT '';
ALTER TABLE dept_methods ADD COLUMN IF NOT EXISTS match_at DOUBLE PRECISION;
CREATE TABLE IF NOT EXISTS dept_checks (id TEXT PRIMARY KEY, system_id TEXT, doer TEXT, sheet_id TEXT, tab TEXT,
    date_from DATE, date_to DATE, sheet TEXT, ours TEXT, match INTEGER, checked_by TEXT, checked_at DOUBLE PRECISION);
CREATE TABLE IF NOT EXISTS dept_doer_alias (department_id TEXT, alias TEXT, doer TEXT,
    PRIMARY KEY (department_id, alias));
CREATE TABLE IF NOT EXISTS warehouse.dept_stage_jobs (system_id TEXT, department_id TEXT, department TEXT,
    system TEXT, row_no INTEGER, row_key TEXT, stage TEXT, doer TEXT, plan_date DATE, actual_date DATE);
ALTER TABLE warehouse.dept_stage_jobs ADD COLUMN IF NOT EXISTS tab TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS written TEXT NOT NULL DEFAULT '';
CREATE INDEX IF NOT EXISTS dept_stage_jobs_dept_idx ON warehouse.dept_stage_jobs (department_id);
CREATE INDEX IF NOT EXISTS dept_stage_jobs_system_idx ON warehouse.dept_stage_jobs (system_id);
CREATE INDEX IF NOT EXISTS dept_stage_jobs_plan_idx ON warehouse.dept_stage_jobs (plan_date);
CREATE INDEX IF NOT EXISTS dept_stage_jobs_open_idx ON warehouse.dept_stage_jobs (plan_date) WHERE actual_date IS NULL;
CREATE INDEX IF NOT EXISTS dept_stage_jobs_done_idx ON warehouse.dept_stage_jobs (actual_date);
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
    db.APP_TABLES.update({"departments", "dept_systems", "dept_checks", "dept_doer_alias", "dept_locked_scores"})
    with db.connection() as con:
        con.execute("CREATE SCHEMA IF NOT EXISTS warehouse")
        con.execute(SCHEMA)
        con.execute(fms_lock.SCHEMA)
        # Until 2026-12-24 a missing Google login was saved like a sheet that does not open: look at those once more.
        con.execute("""UPDATE dept_systems SET proposal='' WHERE proposal LIKE '%in with Google again%'
                       AND proposal NOT LIKE '%"login"%' AND layout=''""")
    from . import fms_answers, fms_doers, fms_remind, fms_report, fms_shelf  # they use this module
    for part in (fms_answers, fms_doers, fms_people, fms_remind, fms_report, fms_shelf):
        part.init()


def _id() -> str:
    return uuid.uuid4().hex[:12]


def _now() -> datetime:
    return datetime.now(ZoneInfo(APP_TZ))


def _today() -> date:
    return _now().date()


# ---- settings ------------------------------------------------------------------

def get_settings() -> dict:
    return {**DEFAULT_SETTINGS, **store.get_setting(SETTINGS_KEY, {})}


def save_settings(values: dict) -> dict:
    s = {"week_start": int(values.get("week_start", 0)), "yellow": float(values.get("yellow", -10)),
         "red": float(values.get("red", -25))}
    if not 0 <= s["week_start"] <= 6:
        raise ValueError("The first day of the week must be 0 (Monday) to 6 (Sunday).")
    if not s["red"] < s["yellow"] <= 0:
        raise ValueError("Limits must be 0 >= yellow > red (for example -10 and -25).")
    s["yellow"], s["red"] = (int(v) if float(v).is_integer() else v for v in (s["yellow"], s["red"]))
    store.set_setting(SETTINGS_KEY, s)
    return s


# ---- departments and systems ---------------------------------------------------------

def list_departments() -> list[dict]:
    return db.rows("SELECT * FROM departments ORDER BY position, name")


def _department(dept_id: str) -> dict:
    r = db.rows("SELECT * FROM departments WHERE id=%s", (dept_id,))
    if not r:
        raise KeyError("Department not found")
    return r[0]


def add_department(name: str) -> dict:
    name = str(name or "").strip()
    if not name:
        raise ValueError("Give the department a name")
    if any(d["name"].lower() == name.lower() for d in list_departments()):
        raise ValueError(f"The '{name}' department already exists")
    pos = (db.rows("SELECT COALESCE(MAX(position), -1) + 1 AS p FROM departments")[0]["p"])
    d = {"id": _id(), "name": name, "position": pos}
    db.execute("INSERT INTO departments VALUES (%s,%s,%s)", (d["id"], d["name"], d["position"]))
    return d


def update_department(dept_id: str, name: str | None = None, position: int | None = None) -> dict:
    d = _department(dept_id)
    if name is not None:
        name = name.strip()
        if not name:
            raise ValueError("Give the department a name")
        db.execute("UPDATE departments SET name=%s WHERE id=%s", (name, dept_id))
        db.execute("UPDATE warehouse.dept_stage_jobs SET department=%s WHERE department_id=%s", (name, dept_id))
        db.execute("UPDATE warehouse.dept_weekly_scores SET department=%s WHERE department_id=%s", (name, dept_id))
    if position is not None:
        db.execute("UPDATE departments SET position=%s WHERE id=%s", (int(position), dept_id))
    return {**d, **_department(dept_id)}


def fms_sheet_ids() -> set[str]:
    """Every Google Sheet that is an FMS system, and the system list itself."""
    ids = {r["spreadsheet_id"] for r in db.rows("SELECT DISTINCT spreadsheet_id FROM dept_systems WHERE spreadsheet_id<>''")}
    return ids | ({master()["spreadsheet_id"]} if master().get("spreadsheet_id") else set())


def sheet_closed_to(who, spreadsheet_id: str) -> bool:
    """An FMS system's sheet (or the system list) is closed to someone without that department."""
    if not spreadsheet_id or who.all_departments:
        return False
    if master().get("spreadsheet_id") == spreadsheet_id:
        return True
    owners = db.rows("SELECT department_id FROM dept_systems WHERE spreadsheet_id=%s", (spreadsheet_id,))
    return bool(owners) and not any(who.sees(r["department_id"]) for r in owners)


def skill_open_to(who, sid: str) -> bool:
    """In chat everyone may use the company's skills, except a system's own skill: that needs its department."""
    return not sid.startswith(SKILL_PREFIX) or who.sees(department_of(sid.removeprefix(SKILL_PREFIX)))


def closed_tables() -> set[str]:
    """Warehouse tables with FMS data: the scores, and synced copies of FMS sheets."""
    sheets = fms_sheet_ids()
    return {"dept_stage_jobs", "dept_weekly_scores"} | {
        c["table"] for c in store.get_setting("sheet_syncs", []) if c["spreadsheet_id"] in sheets}


def refresh_grants() -> None:
    """Call after a system's sheet, the system list or the synced sheets change."""
    db.grant_sql(closed_tables())


def delete_department(dept_id: str) -> None:
    _department(dept_id)
    systems = db.rows("SELECT id FROM dept_systems WHERE department_id=%s", (dept_id,))
    db.execute("DELETE FROM dept_systems WHERE department_id=%s", (dept_id,))  # these two first: a sheet being read, or a
    db.execute("DELETE FROM departments WHERE id=%s", (dept_id,))              # score worked out now, saves nothing for them
    db.execute("DELETE FROM warehouse.dept_stage_jobs WHERE department_id=%s", (dept_id,))
    db.execute("DELETE FROM warehouse.dept_weekly_scores WHERE department_id=%s", (dept_id,))
    for sys_ in systems:
        db.execute("DELETE FROM dept_methods WHERE system_id=%s", (sys_["id"],))
        db.execute("DELETE FROM dept_answers WHERE system_id=%s", (sys_["id"],))
        db.execute("DELETE FROM skills WHERE id=%s", (skill_id(sys_["id"]),))
        db.execute("DELETE FROM dept_checks WHERE system_id=%s", (sys_["id"],))
    db.execute("DELETE FROM dept_doer_alias WHERE department_id=%s", (dept_id,))
    from . import fms_doers, fms_remind  # they use this module
    for part in (fms_lock, fms_doers, fms_remind):
        part.forget(dept_id)
    refresh_grants()


def _system(system_id: str) -> dict:
    r = db.rows("SELECT * FROM dept_systems WHERE id=%s", (system_id,))
    if not r:
        raise KeyError("System not found")
    return r[0]


def department_of(system_id: str) -> str:
    """The system's department id, "" when there is no such system."""
    r = db.rows("SELECT department_id FROM dept_systems WHERE id=%s", (system_id,))
    return r[0]["department_id"] if r else ""


def add_system(department_id: str, *, name: str, kind: str, added_by: str, source: str = "shared",
               spreadsheet_id: str = "", tab: str = "", link: str = "", layout: dict | None = None,
               format: str = "", status: str = ROLL_OUT, more: list[dict] | None = None) -> dict:
    try:
        _department(department_id)
    except KeyError as e:
        raise ValueError(str(e)) from e
    name = str(name or "").strip()
    if not name:
        raise ValueError("Give the system a name")
    if kind not in ("fms", "link"):
        raise ValueError("kind must be 'fms' or 'link'")
    if source not in ("shared", "mine"):
        raise ValueError("source must be 'shared' or 'mine'")
    if kind == "fms" and not (spreadsheet_id and layout and layout.get("stages")):
        raise ValueError("An FMS needs a sheet and its stages (from the preview)")
    if kind == "fms":
        layout = tabs_layout(tab, layout, more)
    if kind == "link" and not (link or spreadsheet_id):
        raise ValueError("Give the link")
    s = {"id": _id(), "department_id": department_id, "name": name, "kind": kind, "source": source,
         "spreadsheet_id": spreadsheet_id, "tab": tab or "", "link": link or (SHEET_URL.format(spreadsheet_id) if spreadsheet_id else ""),
         "layout": json.dumps(layout) if layout else "", "added_by": added_by, "added_at": time.time(),
         "format": str(format or "").strip()[:40], "status": str(status or ROLL_OUT).strip()[:40]}
    db.execute("INSERT INTO dept_systems (id, department_id, name, kind, source, spreadsheet_id, tab, link, layout, "
               "added_by, added_at, format, status) VALUES (%(id)s,%(department_id)s,%(name)s,%(kind)s,%(source)s,"
               "%(spreadsheet_id)s,%(tab)s,%(link)s,%(layout)s,%(added_by)s,%(added_at)s,%(format)s,%(status)s)", s)
    refresh_grants()
    return _system(s["id"])


def tabs_layout(tab: str, layout: dict, more: list[dict] | None) -> dict:
    """The layout to save for a system that counts `tab` and the tabs in `more` ({"tab", "layout"})."""
    parts = [{"tab": tab, "layout": layout or {}}, *(more or [])]
    names = [p["tab"].strip().casefold() for p in parts]
    if len(parts) > 1 and ("" in names or len(set(names)) < len(names)):
        raise ValueError("Name each tab once")
    if any(not p["layout"].get("stages") for p in parts):
        raise ValueError("An FMS needs a sheet and its stages (from the preview)")
    return fms_tabs.layout_of(parts)


def counted(s: dict) -> list[tuple[str, dict]]:
    """The tabs that count for a system, each with its layout. [] before it is set up."""
    return fms_tabs.together(s["tab"], json.loads(s["layout"])) if s["layout"] else []


def counted_tabs(s: dict) -> list[str]:
    return fms_tabs.tabs_of(s["tab"], json.loads(s["layout"])) if s["layout"] else []


def import_systems(rows: list[dict], added_by: str) -> dict:
    """Add or update systems by (department, system name), case-insensitive. Never deletes; a system that is
    already set up keeps its sheet and layout. Sheets not set up yet are stored as links until setup_system."""
    new = updated = 0
    skipped = []
    depts = {d["name"].strip().lower(): d for d in list_departments()}
    for i, r in enumerate(rows, start=2):
        dept, name = str(r.get("department") or "").strip(), str(r.get("system") or "").strip()
        if not name:
            skipped.append({"row": i, "reason": "No system name"})
            continue
        if not dept:
            skipped.append({"row": i, "reason": "No department name"})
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
            skipped.append({"row": i, "reason": "No link"})
            continue
        add_system(d["id"], name=name, kind="link", added_by=added_by, spreadsheet_id=sid, link=link,
                   format=fmt, status=status or ROLL_OUT)
        new += 1
    refresh_grants()
    return {"new": new, "updated": updated, "skipped": skipped}


async def setup_system(system_id: str, *, source: str, spreadsheet_id: str, tab: str, layout: dict, by: str = "",
                       more: list[dict] | None = None) -> dict:
    """Confirm a sheet's layout for a system (imported or re-checked) and read it now. `by`: who confirmed it; a sheet
    from their own Drive is read with their Google login from now on, never with someone else's. `more`: the other tabs
    that count, [] for none; None when nobody was asked (an old page): then `settle_tabs` decides."""
    s = _system(system_id)
    if source not in ("shared", "mine"):
        raise ValueError("source must be 'shared' or 'mine'")
    layout = tabs_layout(tab, layout if spreadsheet_id else {}, more)
    link = s["link"] if s["link"] and spreadsheet_id == s["spreadsheet_id"] else SHEET_URL.format(spreadsheet_id)
    who = by if source == "mine" and by else s["added_by"]
    db.execute("UPDATE dept_systems SET kind='fms', source=%s, spreadsheet_id=%s, tab=%s, link=%s, layout=%s, added_by=%s, "
               "last_error='', tabs='', proposal=CASE WHEN %s THEN '' ELSE proposal END WHERE id=%s",
               (source, spreadsheet_id, tab or "", link, json.dumps(layout), who, more is not None, system_id))
    await asyncio.to_thread(refresh_grants)
    return await first_read(system_id)


async def learn_method(s: dict) -> tuple[dict, list[list[list]]]:
    """What the sheet says beside its jobs, kept for the dashboard: its Rules tab, its tabs in plain words, and where its Plan
    dates come from; also its list of tabs, for the panel and to notice new ones. With it, the top rows of each counted tab ([]: not read)."""
    tabs = await TABS(s)
    before = json.loads(s["tabs"]) if s["tabs"] else tabs
    new = [t for t in tabs if t not in before and not fms_tabs.by_name(t)]
    db.execute("UPDATE dept_systems SET tabs=%s, proposal=CASE WHEN %s AND proposal='' THEN %s ELSE proposal END WHERE id=%s",
               (json.dumps(tabs), bool(new), json.dumps({"new": new}), s["id"]))  # settle_tabs looks whether they count
    rules, texts = [], []
    for tab in (t for t in tabs if fms_method.NOTES.match(t)):
        values = await READER({**s, "tab": tab})
        found = fms_skill.read_rules(values) if fms_method.RULES_TAB.match(tab) else []
        rules = rules or found
        if not found and (lines := fms_method.notes(values)):
            texts.append({"tab": tab, "lines": lines})
    plans, tops = {}, []
    try:
        plans, tops = await _plans(s)
    except Exception as e:  # noqa: BLE001 - the rules are worth keeping without the formulas
        if _too_fast({"error": str(e)}):
            raise
        log.info("Formulas of system %s not read: %s", s["id"], e)
    extra = {"rules": rules, "notes": texts, "plans": plans}
    _keep_method(s, extra=json.dumps(extra), extra_at=time.time())
    return extra, tops


async def _plans(s: dict) -> tuple[dict[str, list], list[list[list]]]:
    """Per counted tab, where the Plan date of each stage comes from, and the tab's top rows. The last rows are looked at too:
    old rows are often pasted as plain dates."""
    saved = db.rows("SELECT sheet FROM dept_methods WHERE system_id=%s AND sheet<>''", (s["id"],))
    last = {p["tab"]: p["last_row"] for p in json.loads(saved[0]["sheet"])} if saved else {}
    wanted, places = [], []
    for tab, layout in counted(s):
        end = layout["data_row"] + 2
        places.append((tab, layout, len(wanted)))
        wanted.append(_area(tab, f"A1:ZZ{end}"))
        if last.get(tab, 0) > end:
            wanted.append(_area(tab, f"A{max(end + 1, last[tab] - 1)}:ZZ{last[tab]}"))
    got = await CELLS(s, wanted)
    out, tops = {}, []
    for (tab, layout, at), nxt in zip(places, [*(p[2] for p in places[1:]), len(got)]):
        values, formulas = got[at]
        tops.append(values)
        if fms_layout.check(values, layout):  # else the read itself says that the layout changed
            out[tab] = fms_method.plans([*formulas[layout["header_row"] - 1:], *(row for _, rows in got[at + 1:nxt] for row in rows)], values, layout)
    return out, tops


def _keep_method(s: dict, **cols) -> None:
    """Keep a part of a system's method, unless the system was removed or set up again since `s` was loaded."""
    names = list(cols)
    db.execute(f"INSERT INTO dept_methods (system_id, {', '.join(names)}) SELECT s.id, {', '.join(['%s'] * len(names))} FROM dept_systems s "
               f"WHERE s.id=%s AND s.layout=%s ON CONFLICT (system_id) DO UPDATE SET {', '.join(f'{n}=EXCLUDED.{n}' for n in names)}",
               (*cols.values(), s["id"], s["layout"]))


async def _rules(s: dict) -> list[dict] | None:
    """The sheet's Rules tab for the system's skill; its method is kept on the way. Never fails the caller."""
    try:
        return (await learn_method(s))[0]["rules"] or None
    except Exception as e:  # noqa: BLE001 - the skill is still drafted without the flow
        log.info("Method of system %s not read: %s", s["id"], e)
        return None


async def learn_methods(limit: int = METHODS_PER_SYNC) -> int:
    """Look at the rules and formulas of the systems where that is longest ago, each at most once a day, and write their skills
    again where the rules are new. The answer: how many told. When Google says it is too much, the rest waits for the next sync."""
    due = db.rows("SELECT s.*, COALESCE(m.extra, '') AS known FROM dept_systems s LEFT JOIN dept_methods m ON m.system_id = s.id "
                  "WHERE s.kind='fms' AND s.layout<>'' AND s.status=%s AND s.last_error='' AND COALESCE(m.extra_at, 0) < %s "
                  "ORDER BY m.extra_at NULLS FIRST, s.added_at LIMIT %s", (ROLL_OUT, time.time() - METHOD_AGE, limit))
    told = 0
    for s in due:
        try:
            extra, tops = await learn_method(s)
            if tops and extra["rules"] != json.loads(s["known"] or "{}").get("rules"):
                await asyncio.to_thread(save_system_skill, s["id"], tops, extra["rules"] or None)
            told += 1
        except Exception as e:  # noqa: BLE001 - what is known stays; the others are still looked at
            log.info("Method of system %s not read: %s", s["id"], e)
            if _too_fast({"error": str(e)}):
                break
            _keep_method(s, extra_at=time.time())
    return told


def _layout_mark(s: dict) -> str:
    return hashlib.md5(s["layout"].encode()).hexdigest()


def _compared(s: dict, own: dict, company: dict[str, list[tuple[int, int]]]) -> dict:
    """The sheet's own score against the jobs of every scored system of that sheet: its score tab counts the whole sheet."""
    same = db.rows("SELECT * FROM dept_systems WHERE spreadsheet_id=%s AND kind='fms' AND layout<>'' AND status=%s", (s["spreadsheet_id"], ROLL_OUT))
    rows = db.rows("SELECT COALESCE(NULLIF(j.tab, ''), x.tab) AS tab, j.stage, j.plan_date, j.actual_date FROM warehouse.dept_stage_jobs j "
                   "JOIN dept_systems x ON x.id = j.system_id WHERE j.system_id = ANY(%s) AND j.plan_date BETWEEN %s AND %s",
                   ([x["id"] for x in same], own["start"], own["end"])) if own["start"] else []
    stages = [(tab, st["name"], st["plan_col"], st["actual_col"]) for x in same for tab, layout in counted(x) for st in layout["stages"]]
    out = fms_match.compare(own, [(r["tab"], r["stage"], r["plan_date"], r["actual_date"]) for r in rows], company, stages)
    return {**out, "together": len(same)}


async def match_score(s: dict) -> dict:
    """Compare the sheet's own score tab ("Data Feeder") with BSM AI's counts for the days at its top, and keep the answer for
    the dashboard. The sheet is only read."""
    tabs = await TABS(s)
    score = [t for t in tabs if fms_feeder.is_score_name(t)]
    if not score:
        heads = await HEADS(s, tabs)
        score = [t for t in tabs if fms_feeder.is_score(t, heads.get(t) or [])]
    grids = {t: await READER({**s, "tab": t}) for t in score}
    tab = fms_match.best(grids)
    out = {"state": "none"}
    if tab:
        own = fms_match.read(grids[tab])
        try:
            company = fms_feeder.counted((await FORMULAS(s, [tab]))[tab], tabs)
        except Exception as e:  # noqa: BLE001 - the counts are compared without them, only the reasons are fewer
            if _too_fast({"error": str(e)}):
                raise
            company = {}
        out = await asyncio.to_thread(_compared, s, own, company)
        if not out["explained"] and (await refresh_system(s["id"])).get("ok"):  # work done since BSM AI last read the sheet
            s = _system(s["id"])
            out = await asyncio.to_thread(_compared, s, own, company)
    _keep_method(s, match=json.dumps({**out, "tab": tab}), match_of=_layout_mark(s), match_at=time.time())
    return out


async def match_scores(limit: int = METHODS_PER_SYNC) -> int:
    """match_score for the systems where that is longest ago, each at most once a day, and again when its stages changed. The
    answer: how many were compared. When Google says it is too much, the rest waits for the next sync."""
    due = db.rows("SELECT s.*, COALESCE(m.match_of, '') AS known FROM dept_systems s LEFT JOIN dept_methods m ON m.system_id = s.id "
                  "WHERE s.kind='fms' AND s.layout<>'' AND s.status=%s AND s.last_error='' "
                  "AND (COALESCE(m.match_at, 0) < %s OR m.match_of <> md5(s.layout)) ORDER BY m.match_at NULLS FIRST, s.added_at LIMIT %s",
                  (ROLL_OUT, time.time() - METHOD_AGE, limit))
    done = 0
    for s in due:
        try:
            await match_score(s)
            done += 1
        except Exception as e:  # noqa: BLE001 - what is known stays; the others are still compared
            log.info("Score tab of system %s not compared: %s", s["id"], e)
            if _too_fast({"error": str(e)}):
                break
            mark = _layout_mark(s)
            _keep_method(s, match_at=time.time(), match_of=mark, **({} if s["known"] == mark else {"match": ""}))
    return done


async def match_now(system_id: str) -> dict:
    """Read the sheet and compare its own score at once. ValueError says why that is not possible."""
    s = _system(system_id)
    if s["kind"] != "fms" or not s["layout"] or s["status"] != ROLL_OUT:
        raise ValueError("This system is not connected yet, so there is nothing to compare")
    if not (read := await refresh_system(system_id)).get("ok"):
        raise ValueError(read["error"])
    try:
        return await match_score(_system(system_id))
    except (ValueError, LookupError):
        raise
    except Exception as e:  # noqa: BLE001 - told to the person who asked
        raise ValueError(LOGIN_LOST if _login_lost(e) else f"Could not read the sheet's score tab: {e}") from e


def matches(systems: list[dict]) -> dict[str, dict]:
    """What match_score said last, per system id; not when it was said about other stages than the system has now."""
    rows = db.rows("SELECT m.system_id, m.match, m.match_at FROM dept_methods m JOIN dept_systems s ON s.id = m.system_id "
                   "WHERE m.system_id = ANY(%s) AND m.match<>'' AND m.match_of = md5(s.layout)", ([s["id"] for s in systems],))
    return {r["system_id"]: {**json.loads(r["match"]), "at": r["match_at"]} for r in rows}


async def first_read(system_id: str) -> dict:
    """Read a newly set-up FMS sheet: draft its skill (with its Rules tab flow and people's answers), then score it."""
    from . import fms_answers  # it uses this module
    s = _system(system_id)
    if s["kind"] != "fms" or not s["layout"]:
        return await refresh_system(system_id)
    try:
        s, read = await _read_settled(s)
    except Exception:  # noqa: BLE001 - refresh_system reads again and records the error for the panel
        return await refresh_system(system_id)
    rules = await _rules(s)
    await asyncio.to_thread(save_system_skill, system_id, [r["top"] for r in read], rules)
    out = await refresh_system(system_id, read)
    await asyncio.to_thread(fms_answers.write_skill, system_id)  # once more: the headings are known only now
    return out


async def redraft_skill(system_id: str) -> dict:
    """Write the system's skill again from its sheet, replacing an edited copy (the admin asked for it)."""
    s = _system(system_id)
    if not s["layout"]:
        raise ValueError("Confirm this system's sheet and stages first")
    tops = [(await READER({**s, "tab": tab}))[:HEAD_ROWS] for tab, _ in counted(s)]
    rules = await _rules(s)
    db.execute("UPDATE skills SET edited=0 WHERE id=%s", (skill_id(system_id),))
    return save_system_skill(system_id, tops, rules)


def skill_id(system_id: str) -> str:
    return SKILL_PREFIX + system_id


def save_system_skill(system_id: str, tops: list[list[list]], rules: list[dict] | None = None) -> dict:
    """Draft the system's skill from its sheet; an admin-edited skill is left as it is. `tops`: the first rows of each
    counted tab."""
    from . import fms_answers  # it uses this module
    s = _system(system_id)
    dept = _department(s["department_id"])["name"]
    sid = skill_id(system_id)
    first, *more = [(tab, layout, top) for (tab, layout), top in zip(counted(s), tops)]
    content = fms_questions.with_section(fms_skill.draft(s["name"], dept, *first, rules=rules, more=more), fms_answers.section(system_id))
    desc = f"{s['name']} ({dept}): stages, doers and how the score is worked out"[:300]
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
    db.execute("DELETE FROM dept_systems WHERE id=%s", (system_id,))  # first: _write_jobs saves only for a system that is there
    db.execute("DELETE FROM warehouse.dept_stage_jobs WHERE system_id=%s", (system_id,))
    db.execute("DELETE FROM dept_checks WHERE system_id=%s", (system_id,))
    db.execute("DELETE FROM dept_methods WHERE system_id=%s", (system_id,))
    db.execute("DELETE FROM dept_answers WHERE system_id=%s", (system_id,))
    db.execute("DELETE FROM skills WHERE id=%s", (skill_id(system_id),))
    refresh_grants()
    recompute(s["department_id"])


# ---- reading sheets -------------------------------------------------------------------

async def _as_owner(system: dict, fn, *args):
    """Run one Google read with the login of the person who added this sheet from their own Drive."""
    token = google_login.CURRENT_USER.set(system.get("added_by") or "")
    try:
        return await asyncio.to_thread(fn, *args)
    finally:
        google_login.CURRENT_USER.reset(token)


def _login_lost(e: BaseException) -> bool:
    """The sheet itself may be fine: the person whose Google login opens it has to sign in again."""
    return isinstance(e.__cause__, google_login.SignInNeeded)


async def _read(system: dict, raw: bool = True) -> list[list]:
    """The whole tab as a grid. Shared-folder sheets via the folder's service account; sheets from someone's own
    Drive via the Google login of the admin who added them. raw: dates as serial numbers, because a date's look
    differs per sheet (12/03 is 3 December in one and 12 March in another)."""
    sid, tab = system["spreadsheet_id"], system.get("tab") or ""
    if system.get("source") == "mine":
        return (await _as_owner(system, mydrive._sheet_values, sid, tab, raw))[2]
    args = {"spreadsheet_id": sid, "header_row": 1, "max_rows": MAX_ROWS, "raw": raw}
    if tab:
        args["tab"] = tab
    data = await mcp_hub.call("gdrive", "sheet_read", args, timeout=120)
    first = ["" if re.fullmatch(r"Column \d+", str(c)) else c for c in data.get("columns", [])]
    return [first, *data.get("rows", [])]


READER = _read  # tests replace this


async def _shown(system: dict) -> list[list]:
    """The whole tab as the sheet shows it (dates as dates), for the chat."""
    return await _read(system, raw=False)


SHOWN = _shown  # tests replace this


async def _tabs(system: dict) -> list[str]:
    """Every tab with cells, in the sheet's order."""
    sid = system["spreadsheet_id"]
    if system.get("source") == "mine":
        return await _as_owner(system, mydrive.tab_names, sid)
    info = await mcp_hub.call("gdrive", "sheet_info", {"spreadsheet_id": sid}, timeout=60)
    return [t["tab"] for t in info.get("tabs", []) if t.get("rows", 1)]


TABS = _tabs  # tests replace this


def _area(tab: str, cells: str) -> str:
    return "'" + tab.replace("'", "''") + f"'!{cells}"


async def _heads(system: dict, tabs: list[str], raw: bool = False) -> dict[str, list[list]]:
    """The top HEAD_ROWS rows of these tabs, as the sheet shows them (raw: dates as serial numbers): a few Google calls
    however many tabs there are."""
    out = {}
    for i in range(0, len(tabs), TABS_PER_CALL):
        some = tabs[i:i + TABS_PER_CALL]
        wanted = [_area(t, f"A1:ZZ{HEAD_ROWS}") for t in some]
        if system.get("source") == "mine":
            grids = await _as_owner(system, mydrive.ranges, system["spreadsheet_id"], wanted, raw)
        else:
            got = await mcp_hub.call("gdrive", "sheet_cells_get",
                                     {"spreadsheet_id": system["spreadsheet_id"], "ranges": wanted}, timeout=60)
            grids = [r.get("raw" if raw else "values") or [] for r in got["ranges"]]
        out.update(zip(some, grids))
    return out


HEADS = _heads  # tests replace this


async def _formulas(system: dict, tabs: list[str]) -> dict[str, list[list]]:
    """The formulas at the top of these tabs, where the company's score tab has the ones that copy the jobs."""
    wanted = [_area(t, fms_feeder.SCAN) for t in tabs]
    if system.get("source") == "mine":
        grids = await _as_owner(system, mydrive.formulas, system["spreadsheet_id"], wanted)
    else:
        got = await mcp_hub.call("gdrive", "sheet_cells_get", {"spreadsheet_id": system["spreadsheet_id"], "ranges": wanted}, timeout=60)
        grids = [r.get("formulas") or [] for r in got["ranges"]]
    return dict(zip(tabs, grids))


FORMULAS = _formulas  # tests replace this


async def _cells(system: dict, wanted: list[str]) -> list[tuple[list[list], list[list]]]:
    """These areas ("'FMS'!A1:C9"), each as (values with dates as numbers, formulas)."""
    if system.get("source") == "mine":
        sid = system["spreadsheet_id"]
        return list(zip(await _as_owner(system, mydrive.ranges, sid, wanted, True), await _as_owner(system, mydrive.formulas, sid, wanted)))
    got = await mcp_hub.call("gdrive", "sheet_cells_get", {"spreadsheet_id": system["spreadsheet_id"], "ranges": wanted}, timeout=60)
    return [(r.get("raw") or [], r.get("formulas") or []) for r in got["ranges"]]


CELLS = _cells  # tests replace this


async def _company_counts(system: dict, tabs: list[str], heads: dict[str, list[list]]) -> dict[str, list[tuple[int, int]]]:
    """The tabs and columns that the company's own score in this sheet counts (fms_feeder); {} when it does not say. It is
    a help, so a sheet without it, or with a score tab that does not open, is judged by its cells."""
    if not (score := [t for t in tabs if fms_feeder.is_score(t, heads.get(t) or [])]):
        return {}
    try:
        return fms_feeder.company(await FORMULAS(system, score), tabs)
    except Exception as e:  # noqa: BLE001
        if _too_fast({"error": str(e)}):
            raise  # Google is busy: the whole look is done once more, or it would be saved without this answer
        log.info("Score formulas of sheet %s not read: %s", system.get("spreadsheet_id"), e)
        return {}


def _job_json(j: ds.StageJob) -> dict:
    d = asdict(j)
    return {**d, "plan": j.plan.isoformat(), "actual": j.actual.isoformat() if j.actual else None}


def _mark_taken(parts: list[dict], spreadsheet_id: str, system_id: str) -> None:
    """A tab that already counts in another system is not ticked: its jobs would count in both."""
    systems = db.rows("SELECT * FROM dept_systems")
    dept = next((s["department_id"] for s in systems if s["id"] == system_id), None)
    taken = _taken([s for s in systems if s["id"] != system_id])
    for p in parts:
        if other := taken.get((spreadsheet_id, p["tab"])):
            p.update(pick=False, note=f"already counted in {other['name'] if other['department_id'] == dept else 'another system'}")


async def preview(spreadsheet_id: str, tab: str, source: str, email: str, system_id: str = "") -> dict:
    """What BSM AI finds in a sheet, for the admin to confirm before saving; with no tab, in every tab that has stages
    ("parts"). The rest of the answer is about the best one. ValueError when the sheet does not open or has no stages."""
    probe, tabs = await _open(_places({"spreadsheet_id": spreadsheet_id, "source": source}, email), "Your Google login")
    if tab.strip():
        tab = find_tab(tabs, tab)
        try:
            parts = await asyncio.to_thread(fms_tabs.judge, [await _stages_in(probe, tab, "")], today=_today())
        except ValueError as e:
            raise ValueError(f"Tab '{tab}': {e}") from e
    else:
        parts = await _find_stages(probe, tabs, "")
    await asyncio.to_thread(_mark_taken, parts, spreadsheet_id, system_id)
    best = parts[0]
    return {**{k: best[k] for k in ("layout", "header", "unparsed", "unread", "rows", "tab")}, "stages": best["layout"]["stages"],
            "sample": [_job_json(j) for j in best["jobs"][:5]], "jobs": len(best["jobs"]), "tabs": tabs,
            "also": [p["tab"] for p in parts[1:]], "source": probe["source"],
            "parts": [{**_part_out(p), "layout": p["layout"], "header": p["header"]} for p in parts]}


# Reading a sheet has two parts. Waiting for Google happens on the server's main line, which answers every request
# meanwhile. Everything else (cells to jobs, saving, scores) runs in a worker thread, or it would keep everybody waiting.
_JOB_COLS = "system_id, row_no, row_key, stage, doer, plan_date, actual_date, tab"  # in StageJob's order
_ALL_COLS = "department_id, department, system, " + _JOB_COLS + ", written"  # the doer as the sheet writes it, where the shown name differs
_READ_FROM = ("department_id", "status", "kind", "source", "spreadsheet_id", "tab", "layout")


def _write_jobs(system: dict, jobs: list[ds.StageJob]) -> bool:
    """Save the jobs read from a system's sheet; nothing is written when they are the saved ones. One writer per system
    at a time. False: the system was removed, closed, moved or set up again since `system` was loaded, so nothing is saved."""
    names = fms_people.joined([system["department_id"]])
    with db.connection() as con, con.transaction():
        now = con.execute("SELECT s.*, d.name AS department FROM dept_systems s JOIN departments d ON d.id = s.department_id "
                          "WHERE s.id=%s FOR UPDATE OF s", (system["id"],)).fetchone()
        if not now or any(now[k] != system[k] for k in _READ_FROM):
            return False
        dept = system["department_id"]
        new = [(dept, now["department"], now["name"], now["id"], j.row_no, j.row_key, j.stage, doer, j.plan, j.actual, j.tab, written)
               for j in jobs for doer, written in [fms_people.as_shown(dept, j.doer, names)]]
        with con.cursor(row_factory=tuple_row) as cur:
            old = cur.execute(f"SELECT {_ALL_COLS} FROM warehouse.dept_stage_jobs WHERE system_id=%s", (system["id"],)).fetchall()
            if Counter(old) == Counter(new):
                return True
            cur.execute("DELETE FROM warehouse.dept_stage_jobs WHERE system_id=%s", (system["id"],))
            with cur.copy(f"COPY warehouse.dept_stage_jobs ({_ALL_COLS}) FROM STDIN") as copy:
                for r in new:
                    copy.write_row(r)
    return True


def _by_person(jobs: list[ds.StageJob], layout: dict) -> list[ds.StageJob]:
    """The jobs with the person that people said a doer is ("HOD" is Ramesh): fms_questions, "person"."""
    people = layout.get("people") or {}
    return [replace(j, doer=people.get(ds.normal_doer(j.doer), j.doer)) for j in jobs] if people else jobs


def _tab_read(values: list[list], tab: str, layout: dict, system: str, once: bool = False) -> dict:
    """What one counted tab holds. `once`: this system has tabs with the same jobs, so what tells its rows apart is kept too."""
    jobs, unparsed = fms_layout.extract(values, layout, system, tab)
    fits, method = fms_layout.check(values, layout), None
    try:
        method = {"tab": tab, **fms_method.read(values, layout)} if fits else None
    except Exception:  # noqa: BLE001 - only the dashboard's "How this system works" needs it; the score must not wait for it
        log.exception("Method of tab %s (%s) not understood", tab, system)
    return {"tab": tab, "fits": fits, "columns": fms_questions.columns(values, layout) if fits else [], "work": fms_questions.work(jobs), "jobs": _by_person(jobs, layout), "top": values[:HEAD_ROWS], "method": method,
            "health": {**fms_layout.health(values, layout), "unparsed": unparsed},
            **({"marks": fms_tabs.marks(values, layout)} if once and fits else {})}


async def _relearn(s: dict) -> dict:
    """The system with what a newer reader finds in the tabs it counts, when an older one set it up: the names, doers and
    stages that one missed. Which tabs count is not touched, and a tab whose stages the new reader would lose stays as it is."""
    saved = json.loads(s["layout"])
    tabs = [(s["tab"], saved), *((m["tab"], m["layout"]) for m in saved.get("more", []))]
    if all(x.get("reader") == fms_layout.READER for _, x in tabs) or not s["tab"]:
        return s
    heads = await HEADS(s, [t for t, _ in tabs], raw=True)
    parts, better = [], False
    for tab, old in tabs:
        layout = {**old, "reader": fms_layout.READER}
        with suppress(ValueError):  # no stages any more: the read itself says that the layout changed
            new = fms_layout.detect(heads[tab], title=tab)
            if not fms_feeder.is_score_name(tab) and fms_layout.check(heads[tab], old) and fms_layout.pairs(old) <= fms_layout.pairs(new):
                told = {(x["plan_col"], x["actual_col"]): x for x in old["stages"] if x.get("answered")}  # a person's word stays
                new = {**new, "stages": [told.get((x["plan_col"], x["actual_col"]), x) for x in new["stages"]],
                       "signature": {**new["signature"], **(old["signature"] if told else {})}, **{k: old[k] for k in ("people", "once") if old.get(k)}}
                layout, better = new, better or new["stages"] != old["stages"]
        parts.append({"tab": tab, "layout": layout})
    out = json.dumps(fms_tabs.layout_of(parts))
    if not db.rows("UPDATE dept_systems SET layout=%s WHERE id=%s AND layout=%s RETURNING id", (out, s["id"], s["layout"])):
        return _system(s["id"])  # set up again meanwhile
    s = {**s, "layout": out}
    if better:
        await asyncio.to_thread(save_system_skill, s["id"], [heads[p["tab"]] for p in parts], await _rules(s))
    return s


async def _read_tabs(s: dict) -> list[dict]:
    """Every counted tab of a system, read one after the other; the cells themselves are not kept. A job that two of them have
    is there once."""
    tabs = counted(s)
    once = any(layout.get("once") for _, layout in tabs)
    read = [await asyncio.to_thread(_tab_read, await READER({**s, "tab": tab}), tab, layout, s["name"], once) for tab, layout in tabs]
    if once and all("marks" in r for r in read):
        await asyncio.to_thread(fms_tabs.count_once, read)
    return read


async def _read_settled(s: dict) -> tuple[dict, list[dict]]:
    """_read_tabs with people's answers in the layout (fms_answers); read once more when they changed it."""
    from . import fms_answers  # it uses this module
    read = await _read_tabs(s)
    now = await asyncio.to_thread(fms_answers.settle, s, read)
    return (s, read) if now["layout"] == s["layout"] else (now, await _read_tabs(now))


def _save_read(s: dict, read: list[dict]) -> dict:
    """The jobs in a system's tabs, saved: all of them or none. LookupError when a tab no longer has its stages where
    they were."""
    if moved := [r["tab"] for r in read if not r["fits"]]:
        raise LookupError(LAYOUT_CHANGED + (f" (tab {', '.join(moved)})" if len(read) > 1 else ""))
    jobs = [j for r in read for j in r["jobs"]]
    health = {k: sum(r["health"][k] for r in read) for k in read[0]["health"]}
    unparsed = health["unparsed"]
    if not _write_jobs(s, jobs):
        return {"ok": True, "skipped": True}
    db.execute("UPDATE dept_systems SET last_error='', last_read_at=%s, unparsed=%s, health=%s WHERE id=%s",
               (time.time(), unparsed, json.dumps(health), s["id"]))
    if parts := [r["method"] for r in read if r["method"]]:
        about = next((what for p in parts if (what := p["lines"]["what"])), "")
        _keep_method(s, about=about, sheet=json.dumps(parts), cols=json.dumps({r["tab"]: {"columns": r["columns"], "work": r["work"]} for r in read}))
    return {"ok": True, "jobs": len(jobs), "unparsed": unparsed}


def settle_people(*also: str) -> None:
    """Work out again who each doer is (fms_people), and score the departments where that changed something, and `also` these."""
    for dept_id in fms_people.settle() | set(also):
        with suppress(KeyError):  # removed meanwhile
            recompute(dept_id)


async def refresh_system(system_id: str, read: list[dict] | None = None, rescore: bool = True) -> dict:
    """Read a system's sheet again (or take what _read_tabs just `read`) and score its department; `rescore` False: the
    caller does that."""
    s = _system(system_id)
    if s["kind"] != "fms" or not s["layout"] or s["status"] != ROLL_OUT:
        return {"ok": True, "skipped": True}
    try:
        if not read:
            s = await _relearn(s)
            s, read = await _read_settled(s)
        out = await asyncio.to_thread(_save_read, s, read)
    except Exception as e:
        msg = str(e) if isinstance(e, (LookupError, ValueError)) or type(e).__name__ == "ToolInputError" \
            else f"Could not read the sheet: {e}"
        msg = LOGIN_LOST if _login_lost(e) else msg.removesuffix(AI_HINT)
        if not isinstance(e, (LookupError, ValueError)) and type(e).__name__ != "ToolInputError":
            log.warning("Department system %s read failed: %s", system_id, e)
        db.execute("UPDATE dept_systems SET last_error=%s WHERE id=%s", (msg[:300], system_id))
        return {"ok": False, "error": msg[:300]}
    if rescore and not out.get("skipped"):
        await asyncio.to_thread(settle_people, s["department_id"])
    return out


async def _read_all(systems: list[dict]) -> dict:
    """Read these systems' sheets again (sorted by department), and score each department after its last one."""
    out = {}
    for dept_id, some in groupby(systems, key=lambda s: s["department_id"]):
        for s in some:
            with suppress(KeyError):  # removed meanwhile
                out[s["id"]] = await refresh_system(s["id"], rescore=False)
        with suppress(KeyError):
            await asyncio.to_thread(recompute, dept_id)
    await asyncio.to_thread(settle_people)
    return out


async def refresh_all() -> dict:
    """Read every connected sheet again, and score each department after its last sheet; soon after a week ends, also lock
    its scores and save its Monday report."""
    from . import fms_report  # it uses this module
    async with _lock:
        out = await _read_all(db.rows("SELECT id, department_id FROM dept_systems WHERE kind='fms' AND layout<>'' AND status=%s "
                                      "ORDER BY department_id, added_at", (ROLL_OUT,)))
        week = fms_lock.due_week(_now(), get_settings()["week_start"])
        if week:
            done = {r["department_id"] for r in fms_lock.rows(week)}
            for d in list_departments():
                if d["id"] not in done:  # also those whose sheets were not read now: their rows may be an older version's
                    await asyncio.to_thread(recompute, d["id"])
            new = fms_lock.lock(week, ROLL_OUT)
            if new or (done and not fms_report.exists(week)):
                await asyncio.to_thread(fms_report.build, week, new)
        return out


async def login_back(email: str) -> None:
    """After a person signed in with Google: read what waited for their login (the company's list, connected sheets, sheets
    whose stages are still to be found)."""
    email = email.lower()

    def waiting() -> list[dict]:
        m = master()
        return [s for s in db.rows("SELECT * FROM dept_systems ORDER BY department_id, added_at") if _waits_for(s, m) == email]
    if _list_waits_for(master()) == email:
        await sync_master()
    async with _lock:  # a refresh that began before the sign-in may still be finding sheets it can't open
        await _read_all([s for s in waiting() if s["layout"]])
    while AUTODETECT["running"]:  # "Connect all sheets" was pressed: it may look at them itself
        await asyncio.sleep(1)
    if any(not s["layout"] for s in waiting()):
        await autodetect_all(only_new=True)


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
        raise ValueError("Give the doer's name as written in the FMS sheet (remembered after the first time)")
    return saved[0]["doer"]


async def run_check(*, sheet_id: str, source: str, tab: str, doer: str, email: str) -> dict:
    """Compare a doer's scoring tab, system by system, with BSM AI's counts for the same doer and dates.
    A row matches only when Planned, Actual, Late, On time and Pending are all equal."""
    values = await READER({"spreadsheet_id": sheet_id, "tab": tab, "source": source, "added_by": email})
    try:
        sc = fms_check.read_scoring(values)
    except ValueError as e:
        if not fms_feeder.is_score(tab or "", values):
            raise
        raise ValueError("This is a system's own score tab, not a doer's. BSM AI compares it by itself: open the system on the Dashboard "
                         "and look at \"Checked against its own score\".") from e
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
            ours = _ours(ds.score_range(jobs_, sc["date_from"], sc["date_to"], whenever=True))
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


# Jobs with their sheet, for the lists that show a row. Those read before jobs had a tab are in the system's only one.
_JOB_ROWS = ("SELECT j.*, s.spreadsheet_id, COALESCE(NULLIF(j.tab, ''), s.tab) AS tab FROM warehouse.dept_stage_jobs j "
             "JOIN dept_systems s ON s.id = j.system_id WHERE ")


def check_jobs(system_id: str, doer: str, start: date, end: date, today: date | None = None) -> list[dict]:
    """BSM AI's stage-jobs behind one accuracy-check cell, to compare with the sheet by hand."""
    today = today or _today()
    s = _system(system_id)
    is_it = fms_people.is_doer([s["department_id"]], doer)
    rows = db.rows(f"{_JOB_ROWS}j.system_id=%s AND j.plan_date BETWEEN %s AND %s "
                   "ORDER BY j.row_no, j.stage", (s["id"], start, end))
    return [_job_out(r, today) for r in rows if is_it(r["department_id"], r["doer"])]


# ---- the company's system list (master sheet) ----------------------------------------------

_SHEET_ID = re.compile(r"/spreadsheets/d/([A-Za-z0-9_-]{6,})")
_RAW_ID = re.compile(r"[A-Za-z0-9_-]{10,}")


def master() -> dict:
    return store.get_setting(MASTER_KEY, {}) or {}


def _save_master(values: dict) -> dict:
    m = {**master(), **values}
    store.set_setting(MASTER_KEY, m)
    return m


async def _read_master(m: dict) -> list[list[dict]]:
    """The system list tab as cells with links: shared folder via the Drive connector, else the admin's own Drive."""
    if m.get("source") == "mine":
        token = google_login.CURRENT_USER.set(m.get("added_by") or "")
        try:
            return await asyncio.to_thread(mydrive._sheet_cells, m["spreadsheet_id"], m.get("tab") or "")
        finally:
            google_login.CURRENT_USER.reset(token)
    data = await mcp_hub.call("gdrive", "sheet_links", {"spreadsheet_id": m["spreadsheet_id"], "tab": m.get("tab") or ""},
                              timeout=120)
    return data.get("rows", [])


MASTER_READER = _read_master  # tests replace this


async def set_master(link: str, tab: str, source: str, email: str) -> dict:
    """Connect the company's system list (link or id) and read it now."""
    link = str(link or "").strip()
    m = _SHEET_ID.search(link)
    sid = m[1] if m else (link if _RAW_ID.fullmatch(link) else "")
    if not sid:
        raise ValueError("Give the link to the system list's Google Sheet")
    if source not in ("shared", "mine"):
        raise ValueError("source must be 'shared' or 'mine'")
    _save_master({"spreadsheet_id": sid, "tab": (tab or "").strip() or MASTER_TAB, "source": source,
                  "added_by": email, "last_error": "", "last_sync_at": None})
    refresh_grants()
    return await sync_master()


def _status_of(text: str) -> str:
    return ROLL_OUT if fms_master.status_text(text) == "Roll out" else fms_master.status_text(text)


def _follow_list(c: dict, it: dict) -> bool:
    """Take a connected system off the old file when the list's own score comes from another one now, so that its stages are
    looked for there. Only while it uses the sheet the list gave last time: one that a person chose stays."""
    before = next(iter(linked_sheets(c)), "")
    if not (c["layout"] and it["scored"] and c["spreadsheet_id"] == before != it["spreadsheet_id"]):
        return False
    if not db.rows("UPDATE dept_systems SET layout='', tab='', tabs='', proposal='', health='', last_error='', last_read_at=NULL "
                   "WHERE id=%s AND spreadsheet_id=%s AND layout=%s RETURNING id", (c["id"], before, c["layout"])):
        return False  # an admin sets it up at this very moment
    db.execute("DELETE FROM warehouse.dept_stage_jobs WHERE system_id=%s", (c["id"],))  # not this system's work any more
    db.execute("DELETE FROM dept_methods WHERE system_id=%s", (c["id"],))
    return True


def _apply_master(items: list[dict], added_by: str) -> dict:
    """Add or update every system of the list. Never deletes: a system no longer listed is only marked."""
    from . import fms_doers  # it uses this module
    new = updated = 0
    touched: set[str] = set()
    depts = {d["name"].strip().lower(): d for d in list_departments()}
    db.execute("UPDATE dept_systems SET in_master=0 WHERE from_master=1")
    order: list[str] = []
    for it in items:
        d = depts.get(it["department"].lower()) or add_department(it["department"])
        depts[it["department"].lower()] = d
        if d["id"] not in order:
            order.append(d["id"])
        links = json.dumps(it["links"])
        first = next((x["url"] for x in it["links"] if x["kind"] == "Sheet"), it["links"][0]["url"] if it["links"] else "")
        status = _status_of(it["status"])
        cur = db.rows("SELECT * FROM dept_systems WHERE department_id=%s AND lower(name)=lower(%s)", (d["id"], it["name"]))
        if not cur:  # moved to another department in the list?
            cur = [x for x in db.rows("SELECT * FROM dept_systems WHERE lower(name)=lower(%s) AND from_master=1 "
                                      "AND in_master=0", (it["name"],))]
            cur = cur if len(cur) == 1 else []
        if cur:
            c = cur[0]
            if _follow_list(c, it):
                touched.add(c["department_id"])
            # A system that is set up keeps its sheet, also when an admin sets it up at this very moment (hence the CASEs).
            db.execute("UPDATE dept_systems SET department_id=%(dept)s, name=%(name)s, format=%(format)s, status=%(status)s, "
                       "pc=%(pc)s, hod=%(hod)s, owner=%(owner)s, links=%(links)s, from_master=1, in_master=1, "
                       "link=CASE WHEN kind='fms' AND layout<>'' THEN link ELSE %(link)s END, "
                       "spreadsheet_id=CASE WHEN kind='fms' AND layout<>'' THEN spreadsheet_id ELSE %(sheet)s END, "
                       "proposal=CASE WHEN (kind='fms' AND layout<>'') OR spreadsheet_id=%(sheet)s THEN proposal ELSE '' END "
                       "WHERE id=%(id)s",
                       {"dept": d["id"], "name": it["name"], "format": it["format"][:40], "status": status[:40],
                        "pc": it["pc"][:80], "hod": it["hod"][:80], "owner": it["owner"][:80], "links": links, "link": first,
                        "sheet": it["spreadsheet_id"], "id": c["id"]})
            if c["department_id"] != d["id"]:
                db.execute("UPDATE warehouse.dept_stage_jobs SET department_id=%s, department=%s WHERE system_id=%s",
                           (d["id"], d["name"], c["id"]))
                fms_doers.copy_contacts(c["id"], c["department_id"], d["id"])
                touched.update({c["department_id"], d["id"]})
            if c["status"] == ROLL_OUT and status != ROLL_OUT:  # no longer scored: its jobs leave the score
                db.execute("DELETE FROM warehouse.dept_stage_jobs WHERE system_id=%s", (c["id"],))
                touched.add(d["id"])
            updated += 1
            continue
        db.execute("INSERT INTO dept_systems (id, department_id, name, kind, source, spreadsheet_id, tab, link, layout, "
                   "added_by, added_at, format, status, pc, hod, owner, links, from_master, in_master) "
                   "VALUES (%s,%s,%s,'link','shared',%s,'',%s,'',%s,%s,%s,%s,%s,%s,%s,%s,1,1)",
                   (_id(), d["id"], it["name"], it["spreadsheet_id"], first, added_by, time.time(), it["format"][:40],
                    status[:40], it["pc"][:80], it["hod"][:80], it["owner"][:80], links))
        new += 1
    no_dept = depts.get(fms_master.NO_DEPARTMENT.lower())
    ordered = [i for i in order if not no_dept or i != no_dept["id"]] + ([no_dept["id"]] if no_dept and no_dept["id"] in order else [])
    for pos, dept_id in enumerate(ordered):
        db.execute("UPDATE departments SET position=%s WHERE id=%s", (pos, dept_id))
    for dept_id in touched:
        recompute(dept_id)
    refresh_grants()
    gone = db.rows("SELECT COUNT(*) AS n FROM dept_systems WHERE from_master=1 AND in_master=0")[0]["n"]
    return {"new": new, "updated": updated, "gone": gone}


async def sync_master() -> dict:
    """Read the system list and bring departments and systems in line with it. The sheet is only read."""
    m = master()
    if not m.get("spreadsheet_id"):
        return {"ok": False, "skipped": True}
    try:
        parsed = fms_master.read(await MASTER_READER(m))
    except Exception as e:  # noqa: BLE001 - shown on the panel; the last good list stays
        msg = str(e) if isinstance(e, ValueError) or type(e).__name__ == "ToolInputError" else f"Could not read the system list: {e}"
        msg = LOGIN_LOST if _login_lost(e) else msg
        _save_master({"last_error": msg[:300]})
        return {"ok": False, "error": msg[:300]}
    async with _lock:
        out = await asyncio.to_thread(_apply_master, parsed["systems"], m.get("added_by") or "")
    _save_master({"last_error": "", "last_sync_at": time.time(), "total": len(parsed["systems"]),
                  "header_row": parsed["header_row"], "skipped": parsed["skipped"][:50]})
    return {"ok": True, **out, "total": len(parsed["systems"]), "skipped": parsed["skipped"]}


# ---- finding a system's stages by itself -------------------------------------------------------

_SKIP_TABS = re.compile(r"^(rules?|how to use|how-to|instructions?|master|data|dashboard|summary|mis|score|scoring)\b", re.I)
# step: "find" (looking for stages) or "connect" (connecting the sure ones)
LOOK_AGAIN = 24 * 3600  # seconds until a sheet without stages or without jobs is looked at once more
BAD_CELLS = 5  # one in so many Plan / Actual cells is not a date: the columns may be the wrong ones
AUTODETECT = {"running": False, "step": "find", "done": 0, "total": 0, "found": 0, "failed": 0, "connected": 0}



def _places(system: dict, who: str) -> list[dict]:
    """Where a sheet not set up yet may open: its own source first, then the other (shared folder / `who`'s Drive)."""
    first = system.get("source") or "shared"
    return [{**system, "source": x, "added_by": who} for x in (first, "mine" if first == "shared" else "shared")
            if x == "shared" or who]


async def _open(places: list[dict], login: str = "Login of the admin who connected it") -> tuple[dict, list[str]]:
    """The first place the sheet opens in, and all its tabs. ValueError with each place's reason when none does;
    `login`: what to call the Google login that was tried."""
    errors, lost = [], None
    for place in places:
        try:
            return place, await TABS(place)
        except Exception as e:  # noqa: BLE001 - try the other place, then report both
            errors.append(f"{login if place['source'] == 'mine' else 'Shared folder'}: {e}")
            lost = e.__cause__ if _login_lost(e) else lost
    raise ValueError("The sheet did not open. " + " ".join(errors)) from lost


async def open_system(s: dict, admins_drive: bool = True) -> tuple[dict, list[str]]:
    """A system's sheet as it can be read now (set up or not) and all its tabs. ValueError when it does not open.
    `admins_drive`: a sheet not set up yet may also be opened with the login of the admin who connected the list."""
    return await _open([s] if s["layout"] else _places(s, (master().get("added_by") or s["added_by"] or "") if admins_drive else ""))


def find_tab(tabs: list[str], want: str) -> str:
    """The tab a person means: its name (case- and space-blind), else the only one containing it."""
    def plain(x: str) -> str:
        return " ".join(x.split()).casefold()
    w = plain(want)
    hits = [t for t in tabs if plain(t) == w] or [t for t in tabs if w and w in plain(t)]
    if len(hits) == 1:
        return hits[0]
    raise ValueError(f"This sheet has {'more than one' if hits else 'no'} tab '{want.strip()}'. Its tabs: {', '.join(tabs)}")


def stage_tabs(tabs: list[str], heads: dict[str, list[list]], company: Iterable[str] = ()) -> tuple[list[dict], dict[str, str]]:
    """The tabs with stage blocks, best first (those in `company`, the company's own choice, before all others), and for the
    tabs that came close why they were not taken. A tab with hardly any date in its Plan cells has counts under "Planned"
    (a score or summary tab), not jobs."""
    good, close = [], {}
    for i, tab in enumerate(tabs):
        grid = heads.get(tab) or []
        try:
            layout = fms_layout.detect(grid, title=tab)
        except ValueError as e:
            if "no Actual column" in str(e):
                close[tab] = str(e).partition(": ")[2]
            continue
        if fms_feeder.is_score(tab, grid) and not fms_feeder.is_score_name(tab):
            close[tab] = "it is the company's own score tab."
            continue
        jobs, unparsed = fms_layout.extract(grid, layout, "")
        if tab not in company and (unparsed > len(jobs) or not jobs and fms_layout.filled(grid, layout)):
            close[tab] = "its Plan cells are not dates."
            continue
        name = tab.strip().lower()
        group = 0 if name == "fms" else 1 if "fms" in name else 3 if _SKIP_TABS.match(name) else 2
        good.append({"tab": tab, "stages": len(layout["stages"]), "layout": layout,
                     "header": [str(c) for c in grid[layout["header_row"] - 1]],
                     "rank": (tab not in company, bool(fms_tabs.SCORE_TAB.match(name)), bool(fms_tabs.COPY.search(name)), not jobs, group,
                              -len(layout["stages"]), i)})
    return sorted(good, key=lambda g: g["rank"]), close


def _nothing_found(tabs: list[str], close: dict[str, str]) -> str:
    def some(names: list[str]) -> str:
        return ", ".join(names[:12]) + (f" and {len(names) - 12} more" if len(names) > 12 else "")
    looked = f"all {len(tabs)} tabs" if len(tabs) != 1 else "the sheet's only tab"
    rest = [t for t in tabs if t not in close]
    parts = [f"No stage blocks found: BSM AI looked in {looked}.", *(f"'{t}': {why}" for t, why in list(close.items())[:3])]
    if rest:
        parts.append(f"No 'Plan' / 'Planned' heading in the first {fms_layout.SCAN_ROWS} rows of: {some(rest)}.")
    return " ".join(parts)


async def _stages_in(probe: dict, tab: str, name: str) -> dict:
    return await asyncio.to_thread(fms_tabs.part, tab, await READER({**probe, "tab": tab}), name)


async def _find_stages(probe: dict, tabs: list[str], name: str, first: Iterable[str] = ()) -> list[dict]:
    """Look at the top of every tab, then read those with work in full and judge which count: one part per tab with
    stages, the best one first. `first`: the tabs that count now, so that the others are judged against them. ValueError when no
    tab has stages."""
    heads = await HEADS(probe, tabs, raw=True) if tabs else {}
    company = await _company_counts(probe, tabs, heads)
    good, close = await asyncio.to_thread(stage_tabs, tabs, heads, company)
    if not good:
        raise ValueError(_nothing_found(tabs, close))
    good.sort(key=lambda g: g["tab"] not in first or bool(fms_tabs.by_name(g["tab"])))
    parts, read = [], 0
    for i, g in enumerate(good):
        if i and g["tab"] not in company and (fms_tabs.by_name(g["tab"]) or read == fms_tabs.MAX_READ):
            parts.append({**{k: g[k] for k in ("tab", "layout", "header")}, "jobs": None, "unparsed": 0, "unread": []})
        else:
            parts.append(await _stages_in(probe, g["tab"], name))
            read += 1
    return await asyncio.to_thread(fms_tabs.judge, parts, company, today=_today())


def _stages_out(layout: dict) -> list[dict]:
    return [{"name": x["name"], "doer": x["doer"], "doer_col": x["doer_col"]} for x in layout["stages"]]


def _part_out(p: dict) -> dict:
    """One tab with stages, for the page: "jobs" None = not read in full."""
    return {**{k: p[k] for k in ("tab", "unparsed", "unread", "from", "to", "pick", "note")},
            "stages": _stages_out(p["layout"]), "jobs": None if p["jobs"] is None else len(p["jobs"]),
            "left_out": p["layout"].get("left_out", [])}


def _together(parts: list[dict]) -> dict:
    """What the tabs that would count come to: the proposal's own numbers."""
    some = [p for p in parts if p["pick"]]
    unread = [{**u, "cell": f"{p['tab']} {u['cell']}" if len(some) > 1 else u["cell"]} for p in some for u in p["unread"]]
    not_read = [p["tab"] for p in parts if p["jobs"] is None and p["note"] == fms_tabs.NOT_READ]
    ask = [p["ask"] for p in parts if p["ask"]]
    if not_read:
        ask.append(f"{len(not_read)} more {'tabs have stages and were' if len(not_read) > 1 else 'tab has stages and was'} not read: "
                   + ", ".join(not_read[:5]) + (" ..." if len(not_read) > 5 else ""))
    return {"tab": some[0]["tab"], "layout": fms_tabs.layout_of(some), "also": [p["tab"] for p in parts if not p["pick"]],
            "left_out": [x for p in some for x in p["layout"].get("left_out", [])], "jobs": sum(len(p["jobs"]) for p in some),
            "unparsed": sum(p["unparsed"] for p in some), "unread": unread[:5], "ask": ask,
            "stages": [x for p in some for x in _stages_out(p["layout"])],
            "parts": [_part_out(p) for p in parts], "layouts": {p["tab"]: p["layout"] for p in parts}}


def _has_stages(s: dict) -> bool:
    """A system whose sheet should have stages: set up as FMS, or FMS / Checklist in the company's list."""
    return s["kind"] == "fms" or fms_master.is_sheet_format(s.get("format") or "")


def _candidates() -> list[dict]:
    """Roll-out FMS / checklist systems with a sheet link whose stages are not pakka yet."""
    return [s for s in db.rows("SELECT * FROM dept_systems WHERE status=%s AND spreadsheet_id<>'' AND layout='' "
                               "ORDER BY added_at", (ROLL_OUT,))
            if _has_stages(s)]


async def propose(system_id: str) -> dict:
    """Open the system's sheet and find its stage blocks in whichever tabs have them; saved for the admin to accept."""
    s = _system(system_id)
    who = master().get("added_by") or s["added_by"]
    opened, tabs = False, []
    try:
        probe, tabs = await _open(_places(s, who))
        opened = True
        parts = await _find_stages(probe, tabs, s["name"])
    except Exception as e:  # noqa: BLE001 - the panel shows why
        # "opened" with an error means: read, and no stages in it. A Google error halfway is not that.
        p = {"error": str(e)[:900], "opened": opened and isinstance(e, ValueError), "tabs": tabs, "at": time.time(),
             "reader": fms_layout.READER,
             **({"login": True} if _login_lost(e) else {})}
        db.execute("UPDATE dept_systems SET proposal=%s WHERE id=%s", (json.dumps(p), system_id))
        return p
    p = {"source": probe["source"], "tabs": tabs, "at": time.time(), "reader": fms_layout.READER, **_together(parts)}
    db.execute("UPDATE dept_systems SET proposal=%s, added_by=%s WHERE id=%s", (json.dumps(p), who, system_id))
    return p


def _looked_at(s: dict) -> bool:
    """BSM AI has looked for this system's stages. A look by an older reader is done once more, one that waited for Google or for
    a Google login too, and one that found no stages or no jobs every day: people may have begun to use the sheet."""
    p = json.loads(s["proposal"]) if s["proposal"] else {}
    done = p.get("reader") == fms_layout.READER and not _too_fast(p) and not p.get("login")
    return done and (bool(p.get("jobs")) or time.time() - p.get("at", 0) < LOOK_AGAIN)


def _too_fast(answer: dict) -> bool:
    """Google refused because of too many reads a minute: nothing is wrong with the sheet."""
    return "(429)" in str(answer.get("error") or "")


async def _patiently(step, again=None) -> dict:
    """The answer of a step that reads sheets; when Google says BSM AI reads too fast, wait and do it (or `again`) once more."""
    out = await step()
    for _ in range(GOOGLE_TRIES):
        if not _too_fast(out):
            break
        await asyncio.sleep(GOOGLE_WAIT)
        out = await (again or step)()
    return out


async def autodetect_all(only_new: bool = False, limit: int | None = None) -> dict:
    """Look for the stages of every system that needs setup (only_new: those with no answer yet, never tried ones first)."""
    todo = sorted((s for s in _candidates() if not (only_new and _looked_at(s))), key=lambda s: bool(s["proposal"]))[:limit]
    AUTODETECT.update(running=True, step="find", done=0, total=len(todo), found=0, failed=0, connected=0)
    try:
        for s in todo:
            p = await _patiently(lambda: propose(s["id"]))
            AUTODETECT["found" if "error" not in p else "failed"] += 1
            AUTODETECT["done"] += 1
    finally:
        AUTODETECT["running"] = False
    return {k: AUTODETECT[k] for k in ("total", "found", "failed")}


async def accept(system_id: str, tabs: list[str] | None = None) -> dict:
    """The admin agrees with the stages BSM AI found: set the system up from its saved proposal. `tabs`: the ones they
    ticked, when they changed BSM AI's choice."""
    s = _system(system_id)
    p = json.loads(s["proposal"]) if s["proposal"] else {}
    if not p.get("layout"):
        raise ValueError("No stages found for this system yet. Press 'Connect all sheets' first, or set it up manually.")
    layouts = p.get("layouts") or {p["tab"]: p["layout"]}
    if tabs is None:
        tabs = fms_tabs.tabs_of(p["tab"], p["layout"])
    if not tabs or any(t not in layouts for t in tabs):
        raise ValueError("Tick at least one of the tabs with stages")
    first, *more = [{"tab": t, "layout": layouts[t]} for t in tabs]
    return await setup_system(system_id, source=p["source"], spreadsheet_id=s["spreadsheet_id"], tab=first["tab"],
                              layout=first["layout"], more=more if "parts" in p else None)


def as_sheet(s: dict, sheet: str) -> dict:
    """The system as the reader of one of its sheets: its own, or one that is only linked to it."""
    if sheet == s["spreadsheet_id"]:
        return {**s, "own": True}
    return {**s, "own": False, "spreadsheet_id": sheet, "source": "shared", "tab": "", "layout": ""}


def linked_sheets(s: dict) -> list[str]:
    """The Google Sheets the company list links for a system, in the order of the panel's Links column."""
    return [i for x in json.loads(s["links"] or "[]") if (i := fms_master.sheet_id(x["url"]))]


def _taken(systems: list[dict]) -> dict[tuple[str, str], dict]:
    """The system that counts a tab, by (sheet, tab), among these systems."""
    return {(s["spreadsheet_id"], t): s for s in systems if s["kind"] == "fms" and s["status"] == ROLL_OUT for t in counted_tabs(s)}


def to_check(systems: list[dict]) -> dict[str, list[str]]:
    """Why a system whose stages were found is not connected by itself. An empty list: it can be connected as it is. `systems`: all
    of them, so that no tab is counted for two."""
    systems = [s for s in systems if s["status"] == ROLL_OUT]
    taken = _taken(systems)
    out: dict[str, list[str]] = {}
    for s in systems:
        p = json.loads(s["proposal"]) if s["proposal"] and not s["layout"] else {}
        if not p.get("layout"):
            continue
        why = []
        if not p["jobs"]:
            why.append("nothing is planned in it yet: BSM AI looks again every day")
        elif p["unparsed"] * BAD_CELLS > p["jobs"]:
            why.append(f"{p['unparsed']} Plan / Actual cells are not dates")
        why += p.get("ask") or []
        mine = fms_tabs.tabs_of(p["tab"], p["layout"])
        if len(mine) > 1 and (others := [_named(x, s) for x in systems if x is not s and x["spreadsheet_id"] == s["spreadsheet_id"]
                                         and _has_stages(x)]):
            others = list(dict.fromkeys(others))
            why.append(f"{', '.join(others)} {'use' if len(others) > 1 else 'uses'} the same sheet: which tabs belong to which system?")
        for tab in mine:
            other = taken.setdefault((s["spreadsheet_id"], tab), s)
            if other is not s:
                why.append(f"{'this tab' if len(mine) == 1 else f'the tab {tab}'} is already counted in {_named(other, s)}")
        out[s["id"]] = why
    return out


def _named(other: dict, s: dict) -> str:
    """Another system's name, for the people who see `s`: they may not see other departments."""
    return other["name"] if other.get("department_id") == s.get("department_id") else "a system of another department"


async def connect_sure(limit: int | None = None) -> dict:
    """Connect every system whose stages were found and that leaves nothing to check, like "Looks right" on each."""
    sure = [sid for sid, why in to_check(db.rows("SELECT * FROM dept_systems ORDER BY added_at")).items() if not why][:limit]
    AUTODETECT.update(running=True, step="connect", done=0, total=len(sure), connected=0, failed=0)
    try:
        for sid in sure:
            try:
                ok = (await _patiently(lambda: accept(sid), lambda: first_read(sid))).get("ok")
            except Exception as e:  # noqa: BLE001 - one system must not stop the others
                log.warning("System %s not connected: %s", sid, e)
                ok = False
            AUTODETECT["connected" if ok else "failed"] += 1
            AUTODETECT["done"] += 1
    finally:
        AUTODETECT["running"] = False
    return {k: AUTODETECT[k] for k in ("total", "connected", "failed")}


async def connect_all() -> dict:
    """Look in every sheet that needs setup, then connect the sure ones: never on an old look."""
    await autodetect_all()
    return await connect_sure()


async def _settle(s: dict) -> bool:
    """Decide which tabs of a connected system count, and read them. What counts now is what the others are judged against, and
    keeps people's answers. When only tabs that came in since are to be decided, nothing else changes: a person may have left the
    others out."""
    new = json.loads(s["proposal"]).get("new")
    saved = json.loads(s["layout"])
    now = {s["tab"]: {k: v for k, v in saved.items() if k != "more"}, **{m["tab"]: m["layout"] for m in saved.get("more", [])}}
    parts = await _find_stages(s, await TABS(s), s["name"], first=now)
    await asyncio.to_thread(_mark_taken, parts, s["spreadsheet_id"], s["id"])
    found = {p["tab"]: p["layout"] for p in parts if p["pick"] and (new is None or p["tab"] in new)}
    tabs = list(found or now) if new is None else [*now, *(t for t in found if t not in now)]
    if set(tabs) == set(now):
        db.execute("UPDATE dept_systems SET proposal='' WHERE id=%s AND layout=%s", (s["id"], s["layout"]))
        return False
    fresh = _system(s["id"])
    if (fresh["layout"], fresh["proposal"]) != (s["layout"], s["proposal"]):  # a person decided meanwhile
        return False
    first, *more = [{"tab": t, "layout": {**now.get(t, found.get(t)), **({"once": True} if found.get(t, {}).get("once") else {})}} for t in tabs]
    await setup_system(s["id"], source=s["source"], spreadsheet_id=s["spreadsheet_id"], tab=first["tab"], layout=first["layout"], more=more)
    return True


async def settle_tabs(limit: int = AUTODETECT_PER_SYNC) -> int:
    """Look through the connected sheets where nobody has decided yet which tabs count: they were connected before a system could
    count several, or a tab came in since. The answer: how many count other tabs now."""
    waiting = [s for s in db.rows("SELECT * FROM dept_systems WHERE status=%s AND kind='fms' AND layout<>'' AND proposal<>'' AND spreadsheet_id<>'' "
                                  "AND last_error='' ORDER BY added_at", (ROLL_OUT,))
               if time.time() - json.loads(s["proposal"]).get("tried", 0) > LOOK_AGAIN]
    changed = 0
    for s in waiting[:limit]:
        try:
            changed += await _settle(s)
        except Exception as e:  # noqa: BLE001 - what counts now goes on counting; the others are still looked at
            log.info("Tabs of system %s not looked through: %s", s["id"], e)
            if _too_fast({"error": str(e)}):
                break
            db.execute("UPDATE dept_systems SET proposal=%s WHERE id=%s AND proposal=%s",
                       (json.dumps({**json.loads(s["proposal"]), "tried": time.time()}), s["id"], s["proposal"]))
    return changed


async def by_itself() -> None:
    """Part of the background sync: find the stages of new systems, connect those that leave nothing open, and decide about tabs."""
    if AUTODETECT["running"]:  # "Connect all sheets" was pressed
        return
    await autodetect_all(only_new=True, limit=AUTODETECT_PER_SYNC)
    await connect_sure(limit=AUTODETECT_PER_SYNC)
    await settle_tabs()


# ---- the FMS panel's list -----------------------------------------------------------------

STATES = ("juda", "setup_baaki", "login_gaya", "sheet_nahi_khuli", "layout_badla", "sirf_link", "band")


def _state(s: dict) -> str:
    if s["status"] != ROLL_OUT:
        return "band"
    if s["kind"] != "fms" or not s["layout"]:
        return "setup_baaki" if s["spreadsheet_id"] else "sirf_link"
    if s["last_error"]:
        if s["last_error"].startswith(LAYOUT_CHANGED):  # may name the tab
            return "layout_badla"
        return "login_gaya" if s["last_error"] == LOGIN_LOST else "sheet_nahi_khuli"
    return "juda"


def _waits_for(s: dict, m: dict) -> str:
    """The email of the person whose Google sign-in this system's sheet waits for, "" for nobody's. `m`: master()."""
    state = _state(s)
    if state == "login_gaya":
        return s["added_by"].lower()
    if state == "setup_baaki" and s["proposal"] and json.loads(s["proposal"]).get("login"):
        return (m.get("added_by") or s["added_by"]).lower()
    return ""


def _list_waits_for(m: dict) -> str:
    """The same for the company's system list."""
    return (m.get("added_by") or "").lower() if m.get("source") == "mine" and m.get("last_error") == LOGIN_LOST else ""


def _sign_ins(emails: list[str], me: str) -> list[dict]:
    """Whose Google login sheets wait for, `me` first. "back": they have signed in, their sheets are being read again."""
    return sorted(({"name": access.name_of(who), "me": who == me.lower(), "sheets": n, "back": google_login.drive_connected(who)}
                   for who, n in Counter(filter(None, emails)).items()), key=lambda x: (not x["me"], -x["sheets"]))


def panel(only: set[str] | None = None, me: str = "") -> dict:
    """Every department's systems with where each one stands, its skill and its last accuracy check.
    `only`: the departments this person sees (None = all, with the company's system list); `me`: their email."""
    checks = last_checks()
    skills = {r["id"] for r in db.rows("SELECT id FROM skills WHERE id LIKE 'sys-%%'")}
    systems = db.rows("SELECT * FROM dept_systems ORDER BY added_at")
    look = to_check(systems)
    out = []
    for d in (d for d in list_departments() if only is None or d["id"] in only):
        mine = []
        for x in (x for x in systems if x["department_id"] == d["id"]):
            mine.append({"id": x["id"], "name": x["name"], "format": x["format"], "status": x["status"],
                         "state": _state(x), "kind": x["kind"], "link": x["link"], "tab": x["tab"],
                         "counted": counted_tabs(x),
                         "source": x["source"], "spreadsheet_id": x["spreadsheet_id"],
                         "last_read_at": x["last_read_at"], "last_error": x["last_error"],
                         "skill_id": skill_id(x["id"]) if skill_id(x["id"]) in skills else None,
                         "check": checks.get(x["id"]), "pc": x["pc"], "hod": x["hod"], "owner": x["owner"],
                         "links": json.loads(x["links"] or "[]"), "in_sheet": bool(x["in_master"]),
                         "from_sheet": bool(x["from_master"]),
                         "proposal": _proposal_out(x["proposal"], look.get(x["id"])) if not x["layout"] else None,
                         "health": json.loads(x["health"]) if x["health"] else None,
                         "tabs": json.loads(x["tabs"]) if x["tabs"] else None})
        counts = {k: sum(1 for x in mine if x["state"] == k) for k in STATES}
        out.append({"id": d["id"], "name": d["name"], "counts": counts, "systems": mine,
                    "match": sum(1 for x in mine if x["check"] and x["check"]["match"]),
                    "mismatch": sum(1 for x in mine if x["check"] and not x["check"]["match"])})
    m = master()
    waits = [_waits_for(s, m) for s in systems if only is None or s["department_id"] in only]
    every = [{"department": d["name"], "status": x["status"]} for d in out for x in d["systems"]]
    return {"departments": out, "summary": fms_master.summary(every),
            "master": {k: m.get(k) for k in ("spreadsheet_id", "tab", "source", "last_sync_at", "last_error", "total",
                                              "skipped")} if m.get("spreadsheet_id") and only is None else None,
            "sign_in": _sign_ins([*waits, _list_waits_for(m) if only is None else ""], me),
            "autodetect": dict(AUTODETECT)}


def _proposal_out(raw: str, look: list[str] | None = None) -> dict | None:
    if not raw:
        return None
    p = json.loads(raw)
    return {**{k: p[k] for k in ("error", "opened", "login", "tab", "source", "stages", "jobs", "unparsed", "unread", "tabs", "also",
                                 "left_out", "parts", "at") if k in p}, "to_check": look or []}


def _no_numbers(s: dict, look: list[str] | None) -> str:
    """Why a rolled-out system has no score."""
    if _state(s) == "sirf_link":
        if linked_sheets(s):
            return f"Not scored: its Format in the company list is {s['format'] or 'empty'}."
        return "It has no Google Sheet, only a link."
    p = json.loads(s["proposal"]) if s["proposal"] else {}
    if _too_fast(p):
        return "Google was busy when BSM AI looked in its sheet. It looks again by itself."
    if p.get("login"):
        return "Its sheet waits for the Google login of the person who connected it."
    if p.get("error"):
        return "Its sheet does not open for BSM AI." if p.get("opened") is False else "No stages (Plan / Actual) found in its sheet."
    if not p:
        return "BSM AI has not looked in its sheet yet."
    return f"Stages found, but not connected yet: {'; '.join(look)}." if look else "Stages found, ready to connect."


# ---- scores ------------------------------------------------------------------------------

def _pairs(con, dept_ids: list[str], start: date, end: date, today: date | None = None,
           system_id: str | None = None) -> list[tuple[str, ds.StageJob]]:
    """(department id, stage-job) of the jobs planned from start to end (both included), and with `today` also of every
    open one planned before it: all that a period's score, delay and "late now" are made of. The saved history is many
    times larger, so it is never loaded whole. StageJob.system holds the system id."""
    when, args = "plan_date BETWEEN %s AND %s", [dept_ids, start, end]
    if today:
        when += " OR (actual_date IS NULL AND plan_date < %s)"
        args.append(today)
    one = " AND system_id=%s" if system_id else ""
    with con.cursor(row_factory=tuple_row) as cur:
        rows = cur.execute(f"SELECT department_id, {_JOB_COLS} FROM warehouse.dept_stage_jobs "
                           f"WHERE department_id = ANY(%s) AND ({when}){one}", [*args, system_id] if one else args).fetchall()
    return [(r[0], ds.StageJob(*r[1:])) for r in rows]


def _stage_pairs(dept_ids: list[str], start: date, end: date, today: date | None = None,
                 system_id: str | None = None) -> list[tuple[str, ds.StageJob]]:
    with db.connection() as con:
        return _pairs(con, dept_ids, start, end, today, system_id)


def jobs_in_range(dept_id: str, start: date, end: date, doer: str | None = None,
                  system: str | None = None) -> list[ds.StageJob]:
    """A department's stage-jobs planned from start to end (both included), optionally one doer / one system id."""
    is_it = fms_people.is_doer([dept_id], doer)
    return [j for d, j in _stage_pairs([dept_id], start, end, system_id=system) if is_it(d, j.doer)]


def _weeks(today: date | None = None) -> list[date]:
    cur = ds.week_start(today or _today(), get_settings()["week_start"])
    return [cur - timedelta(days=7 * i) for i in range(WEEKS_KEPT)]


def _live(week: date, today: date) -> bool:
    """The live scores of this week are still kept."""
    return week >= _weeks(today)[-1]


def unread(dept_id: str) -> list[str]:
    """Scored systems whose sheet could not be read the last time: their jobs are from the last good read."""
    return [r["name"] for r in db.rows("SELECT name FROM dept_systems WHERE department_id=%s AND kind='fms' AND layout<>'' "
                                       "AND status=%s AND last_error<>'' ORDER BY name", (dept_id, ROLL_OUT))]


def recompute(dept_id: str) -> None:
    """Work out a department's weekly scores from its saved jobs. One at a time per department."""
    weeks = _weeks()
    with db.connection() as con, con.transaction():
        d = con.execute("SELECT name FROM departments WHERE id=%s FOR UPDATE", (dept_id,)).fetchone()
        if not d:
            raise KeyError("Department not found")
        names = {r["id"]: r["name"] for r in con.execute("SELECT id, name FROM dept_systems WHERE department_id=%s", (dept_id,))}
        by_week: dict[date, list[ds.StageJob]] = {w: [] for w in weeks}
        shown: dict[str, str] = {}
        jobs = [j for _, j in _pairs(con, [dept_id], weeks[-1], weeks[0] + timedelta(days=6))]
        for j in sorted(jobs, key=lambda j: (j.system, j.row_no)):
            by_week[weeks[(weeks[0] + timedelta(days=6) - j.plan).days // 7]].append(j)
            shown.setdefault(ds.normal_doer(j.doer), j.doer)
        rows = []
        for week, mine in by_week.items():
            def add(system_id, doer, s):
                rows.append((week, dept_id, d["name"], system_id, names.get(system_id, ""), doer, s["planned"], s["done"],
                             s["done_on_time"], s["late"], s["pending"], s["score_pct"]))
            add("", "", ds.score(mine, week))
            for sid, s in ds.scores_by(mine, week, key=lambda j: j.system).items():
                add(sid, "", s)
            for key, s in ds.scores_by(mine, week, key=lambda j: ds.normal_doer(j.doer)).items():
                if key:  # a row without a doer would pass for the department total
                    add("", shown[key], s)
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


def week_of(day: str) -> date:
    return ds.week_start(date.fromisoformat(day), get_settings()["week_start"])


def _headline(week: str | date | None, today: date) -> date:
    first = get_settings()["week_start"]
    if week:
        return ds.week_start(date.fromisoformat(str(week)) if isinstance(week, str) else week, first)
    return ds.week_start(today, first) - timedelta(days=7)  # last full week


def _late(dept_id: str | None, today: date) -> list[dict]:
    where, args = ("department_id=%s AND ", (dept_id, today)) if dept_id else ("", (today,))
    rows = db.rows(f"{_JOB_ROWS}{where.replace('department_id', 'j.department_id')}j.actual_date IS NULL AND j.plan_date < %s", args)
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


def overview(week: str | None = None, today: date | None = None, only: set[str] | None = None) -> dict:
    """`only`: the departments this person sees (None = all)."""
    today = today or _today()
    settings = get_settings()
    head = _headline(week, today)
    cards = []
    closed = fms_lock.locked(head)
    depts = [d for d in list_departments() if only is None or d["id"] in only]
    late_all = [j for j in _late(None, today) if j["department"] in {d["name"] for d in depts}]
    systems = db.rows("SELECT department_id, kind, last_error FROM dept_systems")
    for d in depts:
        by_week = _scores(d["id"])
        this, prev = by_week.get(head, _score_row(None)), by_week.get(head - timedelta(days=7), _score_row(None))
        mine = [s for s in systems if s["department_id"] == d["id"]]
        cards.append({
            "id": d["id"], "name": d["name"], "score": this, "grade": _graded(this, settings),
            "locked": closed.get((d["id"], "", "")),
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
        "today": today.isoformat(), "live": _live(head, today), "settings": settings, "departments": cards,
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
    closed = fms_lock.locked(head)
    score = _scores(dept_id).get(head, _score_row(None))
    rows = db.rows("SELECT * FROM warehouse.dept_weekly_scores WHERE department_id=%s AND week_start=%s "
                   "AND system_id='' AND doer<>''", (dept_id, head))
    known = {ds.normal_doer(r["doer"]) for r in rows}  # then those with only a saved score: their rows left the sheet
    rows += [{**_score_row(None), "doer": r["doer"]} for r in fms_lock.rows(fms_lock.near(head))
             if r["department_id"] == dept_id and not r["system_id"] and ds.normal_doer(r["doer"])
             and ds.normal_doer(r["doer"]) not in known]
    doers = sorted(({"doer": r["doer"], **_score_row(r), "grade": _graded(_score_row(r), settings),
                     "locked": closed.get((dept_id, "", ds.normal_doer(r["doer"])))} for r in rows),
                   key=lambda x: (ds.headline(x) if ds.headline(x) is not None else 1, x["doer"]))
    late = _late(dept_id, today)
    systems = []
    for s in db.rows("SELECT * FROM dept_systems WHERE department_id=%s ORDER BY added_at", (dept_id,)):
        sc = _scores(dept_id, system_id=s["id"]).get(head, _score_row(None))
        systems.append({"id": s["id"], "name": s["name"], "kind": s["kind"], "source": s["source"], "link": s["link"],
                        "tab": ", ".join(counted_tabs(s)), "score": sc, "grade": _graded(sc, settings), "locked": closed.get((dept_id, s["id"], "")),
                        "late_now": sum(1 for j in late if j["system_id"] == s["id"]),
                        "last_read_at": s["last_read_at"], "last_error": s["last_error"], "unparsed": s["unparsed"],
                        "stages": sum(len(x["stages"]) for _, x in counted(s))})
    return {"id": d["id"], "name": d["name"], "week": head.isoformat(), "live": _live(head, today), "score": score,
            "grade": _graded(score, settings), "locked": closed.get((dept_id, "", "")), "doers": doers, "systems": systems, "late_now": len(late)}


def jobs(dept_id: str, system_id: str | None = None, doer: str | None = None, week: str | date | None = None,
         late: bool = False, today: date | None = None, *, weeks: int = 1, stage: str | None = None) -> list[dict]:
    """A department's stage-jobs, optionally one system, doer, stage, `weeks` weeks from `week` (or its MONTH), or late now."""
    today = today or _today()
    _department(dept_id)
    where, args = ["j.department_id=%s"], [dept_id]
    if system_id:
        where.append("j.system_id=%s")
        args.append(system_id)
    if stage:
        where.append("j.stage=%s")
        args.append(stage)
    if weeks == MONTH:
        where.append("j.plan_date BETWEEN %s AND %s")
        args += period(MONTH, week, today)[1:]
    elif week:
        start = date.fromisoformat(week) if isinstance(week, str) else week
        where.append("j.plan_date >= %s AND j.plan_date < %s")
        args += [start, start + timedelta(days=7 * max(1, weeks))]
    if late:
        where.append("j.actual_date IS NULL AND j.plan_date < %s")
        args.append(today)
    rows = db.rows(_JOB_ROWS + " AND ".join(where), tuple(args))
    is_it = fms_people.is_doer([dept_id], doer)
    out = [_job_out(r, today) for r in rows if is_it(dept_id, r["doer"])]
    return sorted(out, key=lambda j: (-j["delay_days"], j["system"], j["row_no"], j["stage"]))


# ---- weak spots: the weakest systems, stages and doers over a period ------------------------

WEAK_WEEKS = range(1, WEEKS_KEPT + 1)
MONTH = 0  # in place of a number of weeks: the days the company's own score covers


def period(weeks: int, week: str | date | None, today: date) -> tuple[date, date, date]:
    """(last full week, first day, last day) of `weeks` full weeks ending with `week` (default: last full week). MONTH: the month
    of the day `week` (default: this month), up to yesterday."""
    if weeks == MONTH:
        first, last = fms_match.month_to_date(today)
        if week:
            first = (date.fromisoformat(week) if isinstance(week, str) else week).replace(day=1)
            last = min(last, (first + timedelta(days=31)).replace(day=1) - timedelta(days=1))
        if last < first:
            raise ValueError("No day of this month is over yet")
        return ds.week_start(last + timedelta(days=1), get_settings()["week_start"]) - timedelta(days=7), first, last
    if weeks not in WEAK_WEEKS:
        raise ValueError(f"Pick 1 to {WEEKS_KEPT} weeks, or 0 for the month")
    head = _headline(week, today)
    return head, head - timedelta(days=7 * (weeks - 1)), head + timedelta(days=6)


def period_scores(dept_ids: list[str], weeks: int = 1, week: str | date | None = None, today: date | None = None, *,
                  system_id: str | None = None, doer: str | None = None) -> dict:
    """Score of these departments (or one system, or one doer) over `weeks` weeks, pooled, with the score of each
    system, doer and stage inside it. Same numbers as the panel: dept_score.score_range over the stage-jobs."""
    today = today or _today()
    settings = get_settings()
    _, start, end = period(weeks, week, today)
    is_it = fms_people.is_doer(dept_ids, doer)
    every = [j for d, j in _stage_pairs(dept_ids, start, end, today, system_id) if is_it(d, j.doer)]
    inside = [j for j in every if start <= j.plan <= end]
    names = {r["id"]: r["name"] for r in db.rows("SELECT id, name FROM dept_systems")}

    def rows(jobs: list[ds.StageJob], key, label: str) -> list[dict]:
        groups: dict[str, list[ds.StageJob]] = {}
        shown: dict[str, str] = {}
        for j in jobs:
            k = key(j)
            groups.setdefault(k, []).append(j)
            shown.setdefault(k, j.doer.strip() if label == "doer" else names.get(j.system, "") if label == "system"
                             else j.stage)
        out = [{label: shown[k], **ds.score_range(g, start, end)} for k, g in groups.items()]
        return sorted(({**r, "grade": _graded(r, settings)} for r in out), key=lambda r: (r["score_pct"], -r["planned"]))

    total = ds.score_range(inside, start, end)
    return {"weeks": weeks, "start": start.isoformat(), "end": end.isoformat(), "today": today.isoformat(),
            "score": total, "grade": _graded(total, settings), "late_now": len(ds.late_now(every, today)),
            "systems": rows(inside, lambda j: j.system, "system"),
            "doers": rows([j for j in inside if ds.normal_doer(j.doer)], lambda j: ds.normal_doer(j.doer), "doer"),
            "stages": rows(inside, lambda j: f"{j.system}|{j.stage}", "stage")}


def by_system(weeks: int = 1, week: str | date | None = None, only: set[str] | None = None,
              today: date | None = None) -> dict:
    """Every connected system side by side (planned, done, score, delay), pooled totals per department and for all, and
    the rolled-out systems "without" numbers, with the reason. `only`: the departments this person sees (None = all)."""
    today = today or _today()
    settings = get_settings()
    head, start, end = period(weeks, week, today)
    depts = {d["id"]: d["name"] for d in list_departments() if only is None or d["id"] in only}
    every = db.rows("SELECT * FROM dept_systems ORDER BY added_at")
    look = to_check(every)
    pairs = _stage_pairs(list(depts), start, end, today)
    by_id: dict[str, list[ds.StageJob]] = {}
    for _, j in pairs:
        by_id.setdefault(j.system, []).append(j)

    def line(jobs: list[ds.StageJob]) -> dict:
        s = fms_weak.side(jobs, start, end, today)
        return {**s, "grade": _graded(s, settings)}

    systems, without = [], []
    for s in every:
        if s["department_id"] not in depts or s["status"] != ROLL_OUT:
            continue
        who = {"system_id": s["id"], "system": s["name"], "department_id": s["department_id"], "department": depts[s["department_id"]]}
        if s["kind"] == "fms" and s["layout"]:
            systems.append({**who, **line(by_id.get(s["id"], [])), "last_read_at": s["last_read_at"],
                            "last_error": s["last_error"], "unparsed": s["unparsed"]})
        else:
            without.append({**who, "why": _no_numbers(s, look.get(s["id"]))})

    def total(jobs: list[ds.StageJob], rows: list[dict]) -> dict:
        worst = max((r for r in rows if r["worst"]), key=lambda r: r["worst"]["days"], default=None)
        return {**line(jobs), "worst": worst and {**worst["worst"], **{k: worst[k] for k in ("system", "system_id", "department_id")}}}

    return {"week": head.isoformat(), "weeks": weeks, "start": start.isoformat(), "end": end.isoformat(),
            "today": today.isoformat(), "total": total([j for _, j in pairs], systems),
            "departments": [{"id": d, "name": n, "total": total([j for dd, j in pairs if dd == d],
                                                               [r for r in systems if r["department_id"] == d])}
                            for d, n in depts.items()],
            "systems": sorted(systems, key=lambda r: (r["score_pct"] is None, r["score_pct"] or 0, -r["planned"])),
            "without": without}


def by_doer(weeks: int = 4, week: str | date | None = None, only: set[str] | None = None, today: date | None = None) -> dict:
    """Every doer in one list, best score first (fms_weak.by_doer), with names. `only`: the departments this person sees."""
    today = today or _today()
    settings = get_settings()
    head, start, end = period(weeks, week, today)
    depts = {d["id"]: d["name"] for d in list_departments() if only is None or d["id"] in only}
    names = {r["id"]: r["name"] for r in db.rows("SELECT id, name FROM dept_systems")}
    out = fms_weak.by_doer(_stage_pairs(list(depts), start, end, today), start, end, today)

    def system(row: dict | None) -> dict | None:
        return row and {**row, "system_id": row["system"], "system": names.get(row["system"], "")}

    def named(row: dict) -> dict:
        return {**row, "department_id": row["department"], "department": depts[row["department"]], "grade": _graded(row, settings),
                "worst": system(row["worst"]), "systems": [{**system(s), "grade": _graded(s, settings)} for s in row["systems"]]}

    return {"week": head.isoformat(), "weeks": weeks, "start": start.isoformat(), "end": end.isoformat(),
            "today": today.isoformat(), "min_jobs": fms_weak.MIN_JOBS,
            "departments": [{"id": d, "name": n} for d, n in depts.items()],
            "doers": [named(r) for r in out["doers"]], "few": [named(r) for r in out["few"]], "no_name": out["no_name"]}


def weak_spots(weeks: int = 4, week: str | None = None, only: set[str] | None = None, today: date | None = None,
               min_jobs: int = fms_weak.MIN_JOBS) -> dict:
    """The days of period(), for the departments in `only` (None = all)."""
    today = today or _today()
    settings = get_settings()
    head, start, end = period(weeks, week, today)
    depts = [d for d in list_departments() if only is None or d["id"] in only]
    dept_names = {d["id"]: d["name"] for d in depts}
    systems = {r["id"]: r["name"] for r in db.rows("SELECT id, name FROM dept_systems")}
    out = fms_weak.breakdown(_stage_pairs(list(dept_names), start, end, today), start, end, today, min_jobs)

    def named(row: dict) -> dict:
        row = {**row, "department_id": row["department"], "department": dept_names.get(row["department"], "")}
        if "system" in row:
            row = {**row, "system_id": row["system"], "system": systems.get(row["system"], "")}
        return {**row, "grade": _graded(row, settings)}

    def system_named(row: dict) -> dict:
        return {**row, "system_id": row["system"], "system": systems.get(row["system"], ""),
                "grade": _graded(row, settings)}

    return {
        "week": head.isoformat(), "weeks": weeks, "start": start.isoformat(), "end": end.isoformat(),
        "current_week": ds.week_start(today, settings["week_start"]).isoformat(), "today": today.isoformat(),
        "min_jobs": min_jobs, "settings": settings,
        "departments": [{"id": d["id"], "name": d["name"]} for d in depts],
        "systems": [named(s) for s in out["systems"]],
        "system_doers": [named(s) for s in out["system_doers"]],
        "doers": [{**named({k: v for k, v in d.items() if k != "systems"}),
                   "systems": [system_named(s) for s in d["systems"]]} for d in out["doers"]],
        "few": out["few"],
    }
