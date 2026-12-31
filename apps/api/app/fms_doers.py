"""Doer list: who each doer of an FMS sheet is (employee ID, WhatsApp number, login email) and each department's HOD.

A doer is a person inside one department; the same name in two departments may be two people. Names come from the sheets, or from
people's answers to "Who is HOD?" (fms_answers). dept_doers has a row per text in the sheets; fms_people says which texts are one person,
and that person's number and email are those of any of the rows, else the number in the employee list.
"""

import csv
import io
import time
from datetime import timedelta

from . import access, db, departments, dept_score as ds, fms_employees as fe, fms_lock, fms_people
from .fms_employees import phone

SCHEMA = """
CREATE TABLE IF NOT EXISTS dept_doers (department_id TEXT, doer_key TEXT, doer TEXT, phone TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '', updated_by TEXT NOT NULL DEFAULT '', updated_at DOUBLE PRECISION,
    PRIMARY KEY (department_id, doer_key));
CREATE INDEX IF NOT EXISTS dept_doers_email_idx ON dept_doers (email);
CREATE TABLE IF NOT EXISTS dept_heads (department_id TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '', updated_by TEXT NOT NULL DEFAULT '', updated_at DOUBLE PRECISION);
ALTER TABLE dept_doers ADD COLUMN IF NOT EXISTS emp_id TEXT NOT NULL DEFAULT '', ADD COLUMN IF NOT EXISTS emp_by TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS person TEXT NOT NULL DEFAULT '';
"""


def init() -> None:
    db.APP_TABLES.update({"dept_doers", "dept_heads"})
    with db.connection() as con:
        con.execute(SCHEMA)


def _email(raw: str) -> str:
    email = access.clean_email(raw)
    if email and not access.EMAIL.fullmatch(email):
        raise ValueError(f"'{email[:60]}' is not a valid email address.")
    return email


def _names(dept_id: str) -> dict[str, str]:
    """Every doer of this department's sheets as it is shown: key -> name."""
    out: dict[str, str] = {}
    for r in db.rows("SELECT DISTINCT doer FROM warehouse.dept_stage_jobs WHERE department_id=%s ORDER BY doer", (dept_id,)):
        if ds.normal_doer(r["doer"]):
            out.setdefault(ds.normal_doer(r["doer"]), " ".join(r["doer"].split()))
    return out


def contacts(dept_id: str, people: dict[str, fe.Employee] | None = None) -> dict[str, dict]:
    """Number, email and employee ID of a department's doers, by the key of the name that is shown. `also`: the other texts of the sheets
    for the person; `listed`: the number is the employee list's; `sure`: BSM AI found the employee by itself."""
    people = fms_people.employees() if people is None else people
    out: dict[str, dict] = {}
    for r in db.rows("SELECT * FROM dept_doers WHERE department_id=%s ORDER BY doer", (dept_id,)):
        key = ds.normal_doer(r["person"]) or r["doer_key"]
        one = out.setdefault(key, {"department_id": dept_id, "doer_key": key, "doer": r["person"] or r["doer"], "phone": "", "email": "", "emp_id": "", "also": [],
                                   "sure": False})
        own = r["doer_key"] == key  # what stands beside the shown name itself goes first
        one.update({c: r[c] for c in ("phone", "email", "emp_id") if r[c] and (own or not one[c])})
        one["sure"] = one["sure"] or r["emp_by"] == fms_people.AUTO
        if not own:
            one["also"].append(r["doer"])
    for r in out.values():
        r["listed"] = not r["phone"] and bool(r["emp_id"] in people and people[r["emp_id"]].phone)
        if r["listed"]:
            r["phone"] = people[r["emp_id"]].phone
    return out


def head(dept_id: str) -> dict:
    r = db.rows("SELECT name, phone FROM dept_heads WHERE department_id=%s", (dept_id,))
    return r[0] if r else {"name": "", "phone": ""}


def listing(only: set[str] | None = None) -> dict:
    """Doers of these departments (None = all): everyone in the sheets, then saved ones no longer in any sheet."""
    today, people = departments._today(), fms_people.employees()
    out = []
    for d in (d for d in departments.list_departments() if only is None or d["id"] in only):
        names, saved = _names(d["id"]), contacts(d["id"], people)
        late: dict[str, int] = {}
        for r in db.rows("SELECT doer, COUNT(*) AS n FROM warehouse.dept_stage_jobs WHERE department_id=%s "
                         "AND actual_date IS NULL AND plan_date < %s GROUP BY doer", (d["id"], today)):
            late[ds.normal_doer(r["doer"])] = late.get(ds.normal_doer(r["doer"]), 0) + r["n"]
        none = {"phone": "", "emp_id": "", "email": "", "also": [], "sure": False}
        rows = [{"doer": names.get(k) or saved[k]["doer"], **{c: saved.get(k, none)[c] for c in none}, "employee": fms_people.brief(people.get(saved.get(k, none)["emp_id"])),
                 "late_now": late.get(k, 0), "in_sheet": k in names}
                for k in names | saved.keys() if k in names or any(saved[k][c] for c in ("phone", "email", "emp_id"))]
        rows.sort(key=lambda x: (not x["in_sheet"], x["doer"].casefold()))
        out.append({"id": d["id"], "name": d["name"], "head": head(d["id"]), "doers": rows})
    return {"departments": out}


def copy_contacts(system_id: str, old_dept: str, new_dept: str) -> None:
    """A system moved to another department: its doers keep their number and email there, unless they have an entry."""
    keys = list({ds.normal_doer(t) for r in db.rows("SELECT DISTINCT doer, written FROM warehouse.dept_stage_jobs WHERE system_id=%s", (system_id,))
                 for t in (r["doer"], r["written"]) if t})
    cols = "doer_key, doer, phone, email, updated_by, updated_at, emp_id, emp_by, person"
    db.execute(f"INSERT INTO dept_doers (department_id, {cols}) SELECT %s, {cols} FROM dept_doers "
               "WHERE department_id=%s AND doer_key = ANY(%s) ON CONFLICT DO NOTHING", (new_dept, old_dept, keys))


def check_id(dept_id: str, name: str, emp_id: str) -> None:
    """ValueError when this name and employee ID do not fit the ones a person saved in the department, or the employee list."""
    emp_id = fms_people.code_of(emp_id)
    employee, who = fms_people.employees().get(emp_id), fe.called(name)
    for r in db.rows("SELECT doer_key, doer, emp_id FROM dept_doers WHERE department_id=%s AND emp_id<>'' AND emp_by=''", (dept_id,)):
        same_name, same_id = r["doer_key"] == ds.normal_doer(name), r["emp_id"].casefold() == emp_id.casefold()
        if same_name and not same_id:
            raise ValueError(f"{r['doer']} already has the employee ID {r['emp_id']}. If this is someone else, write the name so that they differ; "
                             "if the ID is wrong, correct it on the Doers tab.")
        if same_id and not same_name and not employee and fe.called(r["doer"]) != who:
            raise ValueError(f"The employee ID {emp_id} belongs to {r['doer']}. Write the name the same way, or check the ID.")
    if employee and not fe.may_be(name, employee):
        raise ValueError(f"The employee ID {emp_id} belongs to {employee.name}. Write that name, or check the ID.")


def save_id(dept_id: str, name: str, emp_id: str, by: str) -> None:
    db.execute("INSERT INTO dept_doers (department_id, doer_key, doer, emp_id, updated_by, updated_at) VALUES (%s,%s,%s,%s,%s,%s) "
               "ON CONFLICT (department_id, doer_key) DO UPDATE SET emp_id=EXCLUDED.emp_id, emp_by='', updated_by=EXCLUDED.updated_by, updated_at=EXCLUDED.updated_at",
               (dept_id, ds.normal_doer(name), " ".join(name.split()), fms_people.code_of(emp_id), by, time.time()))


def save(dept_id: str, doer: str, phone_: str, email: str, by: str, emp_id: str | None = None, settle: bool = True) -> dict:
    """One doer's number, email and employee ID (None: as it was), given back as saved. The ID holds for every way the sheets write the
    doer; doers with one ID are one person. `settle` False: the caller puts it into the scores."""
    departments._department(dept_id)
    number, mail = phone(phone_), _email(email)
    name = fms_people.find([dept_id], doer).get(dept_id) or contacts(dept_id).get(ds.normal_doer(doer), {}).get("doer")
    if not name:
        raise ValueError(f"'{str(doer)[:60]}' is not a doer in this department's sheets. Write the name as in the sheet.")
    key = ds.normal_doer(name)
    old = contacts(dept_id).get(key) or {"emp_id": "", "phone": "", "listed": False}
    code = old["emp_id"] if emp_id is None else fms_people.code_of(emp_id)
    kept = "" if old["listed"] and number == old["phone"] else number  # the list's own number is not copied: a newer list may have another
    texts = fms_people.texts(dept_id, name)
    if code != old["emp_id"] and texts:
        fms_people.say([(dept_id, t) for t in texts], code, by)
    with db.connection() as con, con.transaction():
        con.execute("UPDATE dept_doers SET phone='', email='' WHERE department_id=%s AND doer_key = ANY(%s)", (dept_id, [key, *map(ds.normal_doer, texts)]))
        con.execute("INSERT INTO dept_doers (department_id, doer_key, doer, phone, email, updated_by, updated_at) VALUES (%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT (department_id, doer_key) DO UPDATE SET phone=EXCLUDED.phone, email=EXCLUDED.email, updated_by=EXCLUDED.updated_by, "
                    "updated_at=EXCLUDED.updated_at", (dept_id, key, name, kept, mail, by, time.time()))
        if not texts:  # no longer in any sheet: its row is all there is
            con.execute("UPDATE dept_doers SET emp_id=%s, emp_by='' WHERE department_id=%s AND doer_key=%s", (code, dept_id, key))
        con.execute("DELETE FROM dept_doers WHERE phone='' AND email='' AND emp_id='' AND emp_by='' AND person=''")
    if settle and code != old["emp_id"]:
        departments.settle_people()
    employee = fms_people.employees().get(code)
    return {"phone": kept or (employee.phone if employee else ""), "email": mail, "emp_id": code}


def save_head(dept_id: str, name: str, phone_: str, by: str) -> dict:
    departments._department(dept_id)
    name, number = " ".join(str(name or "").split())[:80], phone(phone_)
    db.execute("INSERT INTO dept_heads VALUES (%s,%s,%s,%s,%s) ON CONFLICT (department_id) DO UPDATE SET name=EXCLUDED.name, "
               "phone=EXCLUDED.phone, updated_by=EXCLUDED.updated_by, updated_at=EXCLUDED.updated_at",
               (dept_id, name, number, by, time.time()))
    return {"name": name, "phone": number}


def paste(text: str, only: set[str] | None, by: str) -> dict:
    """Rows of Department, Doer, WhatsApp number, Email, Employee ID copied from a sheet (tabs) or a CSV. Good rows are saved; the
    others come back with their line number and reason. An empty number, email or ID keeps what is saved."""
    depts = {d["name"].strip().casefold(): d["id"] for d in departments.list_departments() if only is None or d["id"] in only}
    text = str(text or "").strip("\r\n")
    saved, problems = 0, []
    for line, row in enumerate(csv.reader(io.StringIO(text), delimiter="\t" if "\t" in text else ","), 1):
        dept, doer, number, email, emp_id = ([c.strip() for c in row] + [""] * 5)[:5]
        if not any((dept, doer, number, email, emp_id)) or (line == 1 and doer.casefold() in ("doer", "doer name", "name")):
            continue
        try:
            dept_id = depts.get(dept.casefold())
            if not dept_id:
                raise ValueError(f"Department '{dept[:60]}' not found")
            old = contacts(dept_id).get(ds.normal_doer(fms_people.find([dept_id], doer).get(dept_id, doer)), {})
            save(dept_id, doer, number or (f"+{old['phone']}" if old.get("phone") else ""), email or old.get("email", ""), by, emp_id or None, settle=False)
            saved += 1
        except ValueError as e:
            problems.append({"line": line, "doer": doer[:60], "reason": str(e)})
    if saved:
        departments.settle_people()
    return {"saved": saved, "problems": problems}


def forget(dept_id: str) -> None:
    db.execute("DELETE FROM dept_doers WHERE department_id=%s", (dept_id,))
    db.execute("DELETE FROM dept_heads WHERE department_id=%s", (dept_id,))


# ---- My score: a signed-in person's own jobs, by the email on the list ------------------------

def _linked(email: str) -> list[dict]:
    """The doers with this email, each as it is shown."""
    email = access.clean_email(email)
    rows = db.rows("SELECT * FROM dept_doers WHERE email=%s ORDER BY department_id, doer", (email,)) if email else []
    return [{**r, "doer": r["person"] or r["doer"], "doer_key": ds.normal_doer(r["person"]) or r["doer_key"]} for r in rows]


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
