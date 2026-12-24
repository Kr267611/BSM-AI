"""Doer list: who each doer of an FMS sheet is (WhatsApp number, login email) and each department's HOD.

A doer is a name inside one department, compared case- and space-blind like the score: the same name in two departments may
be two people. Names come from the sheets; only numbers and emails are typed in here.
"""

import csv
import io
import re
import time
from datetime import timedelta

from . import access, db, departments, dept_score as ds, fms_lock

COUNTRY = "91"

SCHEMA = """
CREATE TABLE IF NOT EXISTS dept_doers (department_id TEXT, doer_key TEXT, doer TEXT, phone TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '', updated_by TEXT NOT NULL DEFAULT '', updated_at DOUBLE PRECISION,
    PRIMARY KEY (department_id, doer_key));
CREATE INDEX IF NOT EXISTS dept_doers_email_idx ON dept_doers (email);
CREATE TABLE IF NOT EXISTS dept_heads (department_id TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '', updated_by TEXT NOT NULL DEFAULT '', updated_at DOUBLE PRECISION);
"""


def init() -> None:
    db.APP_TABLES.update({"dept_doers", "dept_heads"})
    with db.connection() as con:
        con.execute(SCHEMA)


def phone(raw: str) -> str:
    """Digits as WhatsApp wants them (country code first), "" for empty. ValueError when it can't be a number."""
    text = str(raw or "").strip()
    if not text:
        return ""
    text = re.sub(r"\.0+$", "", text)  # a number column copied as decimals
    digits = re.sub(r"[\s().+-]", "", text)
    if digits.isdecimal() and digits.isascii():
        if len(digits) == 11 and digits.startswith("0"):
            digits = digits[1:]
        if len(digits) == 10:
            return COUNTRY + digits
        if digits.startswith(COUNTRY):
            if len(digits) == 12:
                return digits
        elif text.startswith("+") and 11 <= len(digits) <= 15 and not digits.startswith("0"):
            return digits  # without the plus it is more likely a mistyped number, and would reach a stranger
    raise ValueError(f"'{text[:30]}' is not a phone number. Give 10 digits, or + and the number with its country code.")


def _email(raw: str) -> str:
    email = access.clean_email(raw)
    if email and not access.EMAIL.fullmatch(email):
        raise ValueError(f"'{email[:60]}' is not a valid email address.")
    return email


def _names(dept_id: str) -> dict[str, str]:
    """Every doer named in this department's sheets: key -> the name as the sheet writes it."""
    out: dict[str, str] = {}
    for r in db.rows("SELECT DISTINCT doer FROM warehouse.dept_stage_jobs WHERE department_id=%s ORDER BY doer", (dept_id,)):
        if ds.normal_doer(r["doer"]):
            out.setdefault(ds.normal_doer(r["doer"]), " ".join(r["doer"].split()))
    return out


def contacts(dept_id: str) -> dict[str, dict]:
    """Saved numbers and emails of a department by doer key."""
    return {r["doer_key"]: r for r in db.rows("SELECT * FROM dept_doers WHERE department_id=%s", (dept_id,))}


def head(dept_id: str) -> dict:
    r = db.rows("SELECT name, phone FROM dept_heads WHERE department_id=%s", (dept_id,))
    return r[0] if r else {"name": "", "phone": ""}


def listing(only: set[str] | None = None) -> dict:
    """Doers of these departments (None = all): everyone in the sheets, then saved ones no longer in any sheet."""
    today = departments._today()
    out = []
    for d in (d for d in departments.list_departments() if only is None or d["id"] in only):
        names, saved = _names(d["id"]), contacts(d["id"])
        late: dict[str, int] = {}
        for r in db.rows("SELECT doer, COUNT(*) AS n FROM warehouse.dept_stage_jobs WHERE department_id=%s "
                         "AND actual_date IS NULL AND plan_date < %s GROUP BY doer", (d["id"], today)):
            late[ds.normal_doer(r["doer"])] = late.get(ds.normal_doer(r["doer"]), 0) + r["n"]
        rows = [{"doer": names.get(k) or saved[k]["doer"], "phone": saved.get(k, {}).get("phone", ""),
                 "email": saved.get(k, {}).get("email", ""), "late_now": late.get(k, 0), "in_sheet": k in names}
                for k in names | saved.keys()]
        rows.sort(key=lambda x: (not x["in_sheet"], x["doer"].casefold()))
        out.append({"id": d["id"], "name": d["name"], "head": head(d["id"]), "doers": rows})
    return {"departments": out}


def copy_contacts(system_id: str, old_dept: str, new_dept: str) -> None:
    """A system moved to another department: its doers keep their number and email there, unless they have an entry."""
    keys = list({ds.normal_doer(r["doer"]) for r in
                 db.rows("SELECT DISTINCT doer FROM warehouse.dept_stage_jobs WHERE system_id=%s", (system_id,))})
    db.execute("INSERT INTO dept_doers SELECT %s, doer_key, doer, phone, email, updated_by, updated_at FROM dept_doers "
               "WHERE department_id=%s AND doer_key = ANY(%s) ON CONFLICT DO NOTHING", (new_dept, old_dept, keys))


def save(dept_id: str, doer: str, phone_: str, email: str, by: str) -> dict:
    """One doer's number and email, given back as saved; both empty removes the entry."""
    departments._department(dept_id)
    key, number, mail = ds.normal_doer(doer), phone(phone_), _email(email)
    name = _names(dept_id).get(key) or contacts(dept_id).get(key, {}).get("doer")
    if not name:
        raise ValueError(f"'{str(doer)[:60]}' is not a doer in this department's sheets. Write the name as in the sheet.")
    if not number and not mail:
        db.execute("DELETE FROM dept_doers WHERE department_id=%s AND doer_key=%s", (dept_id, key))
        return {"phone": "", "email": ""}
    db.execute("INSERT INTO dept_doers VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (department_id, doer_key) DO UPDATE SET "
               "doer=EXCLUDED.doer, phone=EXCLUDED.phone, email=EXCLUDED.email, updated_by=EXCLUDED.updated_by, "
               "updated_at=EXCLUDED.updated_at", (dept_id, key, name, number, mail, by, time.time()))
    return {"phone": number, "email": mail}


def save_head(dept_id: str, name: str, phone_: str, by: str) -> dict:
    departments._department(dept_id)
    name, number = " ".join(str(name or "").split())[:80], phone(phone_)
    db.execute("INSERT INTO dept_heads VALUES (%s,%s,%s,%s,%s) ON CONFLICT (department_id) DO UPDATE SET name=EXCLUDED.name, "
               "phone=EXCLUDED.phone, updated_by=EXCLUDED.updated_by, updated_at=EXCLUDED.updated_at",
               (dept_id, name, number, by, time.time()))
    return {"name": name, "phone": number}


def paste(text: str, only: set[str] | None, by: str) -> dict:
    """Rows of Department, Doer, WhatsApp number, Email copied from a sheet (tabs) or a CSV. Good rows are saved; the others
    come back with their line number and reason. An empty number or email keeps what is saved."""
    depts = {d["name"].strip().casefold(): d["id"] for d in departments.list_departments() if only is None or d["id"] in only}
    text = str(text or "").strip("\r\n")
    saved, problems = 0, []
    for line, row in enumerate(csv.reader(io.StringIO(text), delimiter="\t" if "\t" in text else ","), 1):
        dept, doer, number, email = ([c.strip() for c in row] + [""] * 4)[:4]
        if not any((dept, doer, number, email)) or (line == 1 and doer.casefold() in ("doer", "doer name", "name")):
            continue
        try:
            dept_id = depts.get(dept.casefold())
            if not dept_id:
                raise ValueError(f"Department '{dept[:60]}' not found")
            old = contacts(dept_id).get(ds.normal_doer(doer), {})
            save(dept_id, doer, number or (f"+{old['phone']}" if old.get("phone") else ""), email or old.get("email", ""), by)
            saved += 1
        except ValueError as e:
            problems.append({"line": line, "doer": doer[:60], "reason": str(e)})
    return {"saved": saved, "problems": problems}


def forget(dept_id: str) -> None:
    db.execute("DELETE FROM dept_doers WHERE department_id=%s", (dept_id,))
    db.execute("DELETE FROM dept_heads WHERE department_id=%s", (dept_id,))


# ---- My score: a signed-in person's own jobs, by the email on the list ------------------------

def _linked(email: str) -> list[dict]:
    email = access.clean_email(email)
    return db.rows("SELECT * FROM dept_doers WHERE email=%s ORDER BY department_id, doer", (email,)) if email else []


def is_linked(email: str) -> bool:
    return bool(_linked(email))


def my_score(email: str) -> dict:
    """Last full week, last 4 weeks and late jobs of the doers this email stands for. Nothing about anyone else."""
    mine = {(r["department_id"], r["doer_key"]): r for r in _linked(email)}
    if not mine:
        return {"linked": False}
    today, settings = departments._today(), departments.get_settings()
    dept_names = {d["id"]: d["name"] for d in departments.list_departments()}
    systems = {r["id"]: r["name"] for r in db.rows("SELECT id, name FROM dept_systems")}
    _, first, final = departments.period(4, None, today)
    jobs = [j for d, j in departments._stage_pairs(sorted({d for d, _ in mine}), first, final) if (d, ds.normal_doer(j.doer)) in mine]

    def over(weeks: int) -> dict:
        _, start, end = departments.period(weeks, None, today)
        s = ds.score_range(jobs, start, end)
        return {"start": start.isoformat(), "end": end.isoformat(), "score": s, "grade": departments._graded(s, settings)}

    last, month = over(1), over(4)
    week = departments.period(1, None, today)[1]
    saved = [v for (d, s, k), v in fms_lock.locked(week).items() if not s and (d, k) in mine]
    if saved:
        planned, done, on_time = (sum(v[c] for v in saved) for c in ("planned", "done", "done_on_time"))
        last["locked"] = {"planned": planned, "done": done, "done_on_time": on_time, "late": done - on_time,
                          "pending": planned - done, "score_pct": ds.company_score(planned, done, on_time),
                          "locked_at": max(v["locked_at"] for v in saved), "from": saved[0]["from"]}
    else:
        last["locked"] = None
    start, end = week - timedelta(days=21), week + timedelta(days=6)
    by_system: dict[str, list] = {}
    for j in jobs:
        by_system.setdefault(j.system, []).append(j)
    rows = [{"system": systems.get(sid, ""), **s, "grade": departments._graded(s, settings)}
            for sid, group in by_system.items() if (s := ds.score_range(group, start, end))["planned"]]
    late = [r for d in sorted({d for d, _ in mine}) for r in departments._late(d, today) if (d, ds.normal_doer(r["doer"])) in mine]
    return {"linked": True, "names": [{"doer": r["doer"], "department": dept_names.get(d, "")} for (d, _), r in mine.items()],
            "last_week": last, "four_weeks": month, "systems": sorted(rows, key=lambda r: r["score_pct"]),
            "late": sorted(late, key=lambda j: -j["delay_days"])}
