"""The employee list in the app, and which employee each doer is. fms_employees decides, here it is kept and put into the jobs.

A person written in several ways is one doer with one score: warehouse.dept_stage_jobs.doer holds the one name that is shown,
`written` the sheet's own text where it differs. Who is who stands in dept_doers, by the text in the sheet: `emp_id`, `person` (the name
that is shown instead) and `emp_by`: who said so. `settle` works it all out again after every read; what a person said stays.
"""

import threading
import time
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import astuple, fields

from . import db, dept_score as ds, fms_employees as fe, store

LIST_KEY = "fms_employee_list"  # settings: when and by whom the list was added
BY_PERSON, AUTO, NOBODY, APART = "", "auto", "nobody", "apart"  # emp_by; NOBODY: nobody of the list; APART: not the one of the same name
FOUND = 20      # employees shown for a search
_one = threading.Lock()  # one settle at a time

SCHEMA = """
CREATE TABLE IF NOT EXISTS fms_employees (code TEXT PRIMARY KEY, name TEXT NOT NULL, team TEXT NOT NULL DEFAULT '', division TEXT NOT NULL DEFAULT '',
    designation TEXT NOT NULL DEFAULT '', phone TEXT NOT NULL DEFAULT '', position INTEGER NOT NULL DEFAULT 0);
"""
_COLS = ", ".join(f.name for f in fields(fe.Employee))


def init() -> None:
    db.APP_TABLES.add("fms_employees")
    with db.connection() as con:
        con.execute(SCHEMA)


# ---- the list ------------------------------------------------------------------------------------

def save_list(name: str, data: bytes, by: str) -> dict:
    """Take the employees of an uploaded file in place of the ones there. ValueError: nothing changes."""
    got = fe.read_file(name, data)
    with db.connection() as con, con.transaction():
        con.execute("DELETE FROM fms_employees")
        with con.cursor() as cur:
            cur.executemany(f"INSERT INTO fms_employees ({_COLS}, position) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                            [(*astuple(e), i) for i, e in enumerate(got["employees"])])
    store.set_setting(LIST_KEY, {"count": len(got["employees"]), "by": by, "at": time.time(), "file": name[:120]})
    return {"employees": len(got["employees"]), "problems": got["problems"]}


def employees() -> dict[str, fe.Employee]:
    return {r["code"]: fe.Employee(**r) for r in db.rows(f"SELECT {_COLS} FROM fms_employees ORDER BY position")}


def brief(e: fe.Employee | None) -> dict | None:
    """An employee for the page and the bot: without the number."""
    return e and {"code": e.code, "name": e.name, "team": e.team, "designation": e.designation}


def search(text: str) -> list[dict]:
    """Employees by code, or by words of the name, team and designation."""
    words = str(text or "").casefold().split()
    if not words:
        return []
    every = employees().values()
    exact = [e for e in every if e.code.casefold() == " ".join(words)]
    named = [e for e in every if e not in exact and all(w in f"{e.name} {e.team} {e.designation}".casefold() for w in words)]
    named.sort(key=lambda e: not e.name.casefold().startswith(words[0]))
    return [brief(e) for e in (exact + named)[:FOUND]]


def code_of(text: str) -> str:
    """An employee ID as the list writes it. ValueError when there is a list and nobody has it."""
    code = " ".join(str(text or "").split())[:30]
    known = {c.casefold(): c for c in employees()}
    if code and known and code.casefold() not in known:
        raise ValueError(f"Nobody in the employee list has the ID {code}.")
    return known.get(code.casefold(), code)


# ---- who is who ----------------------------------------------------------------------------------

def _rows(dept_ids: Iterable[str] | None = None) -> dict[tuple[str, str], dict]:
    some = "" if dept_ids is None else " WHERE department_id = ANY(%s)"
    return {(r["department_id"], r["doer_key"]): r for r in db.rows(f"SELECT * FROM dept_doers{some}", (list(dept_ids),) if some else None)}


def joined(dept_ids: Iterable[str] | None = None) -> dict[tuple[str, str], str]:
    """(department, a text of the sheets as normal_doer) -> the name shown for it, where that is another one."""
    return {k: r["person"] for k, r in _rows(dept_ids).items() if r["person"]}


def _departments() -> dict[str, str]:
    return {r["id"]: r["name"] for r in db.rows("SELECT id, name FROM departments ORDER BY position, name")}


def _named() -> dict[tuple[str, str], tuple[str, int]]:
    """Every doer of the sheets by (department, normal_doer): the text as most cells write it, and its jobs."""
    texts: dict[tuple[str, str], Counter] = defaultdict(Counter)
    for r in db.rows("SELECT department_id, COALESCE(NULLIF(written, ''), doer) AS doer, COUNT(*) AS n FROM warehouse.dept_stage_jobs GROUP BY 1, 2 ORDER BY 2"):
        if k := ds.normal_doer(r["doer"]):
            texts[r["department_id"], k][" ".join(r["doer"].split())] += r["n"]
    return {k: (c.most_common(1)[0][0], c.total()) for k, c in texts.items()}


def _look() -> tuple[dict, dict, dict, dict, dict]:
    """(departments, employees, dept_doers rows, doers, what fms_employees.match found for each doer)."""
    departments, people, rows, named = _departments(), employees(), _rows(), _named()
    doers = {}
    for k, (text, jobs) in named.items():
        if k[0] in departments:
            r = rows.get(k) or {"emp_id": "", "emp_by": ""}
            told = "" if r["emp_by"] == NOBODY else (r["emp_id"] or None) if r["emp_by"] == BY_PERSON else None
            doers[k] = fe.Doer(k[0], text, jobs, told, r["emp_by"] == APART)
    return departments, people, rows, doers, dict(zip(doers, fe.match(list(doers.values()), departments, list(people.values()))))


def settle() -> set[str]:
    """Work out again who each doer is and under which name the jobs count. Gives the departments whose scores changed."""
    with _one:
        departments, people, rows, doers, found = _look()
        shown: dict[tuple[str, str], str] = {}
        for dept in departments:
            some = {k: fe.Doer(dept, d.name, d.jobs, found[k].code, d.alone) for k, d in doers.items() if k[0] == dept}
            before = {d.name: rows[k]["person"] for k, d in some.items() if k in rows}
            names = fe.names(list(some.values()), people, before, fe.order(departments, dept))
            many = Counter(names.values())
            shown.update({k: names[d.name] for k, d in some.items() if many[names[d.name]] > 1 or ds.normal_doer(names[d.name]) != k[1]})
        return _keep(rows, doers, found, shown)


def _keep(rows: dict, doers: dict, found: dict, shown: dict) -> set[str]:
    """Save who each doer is, and give the jobs the names that are shown."""
    changed, now = set(), time.time()
    there = {(k[0], ds.normal_doer(shown.get(k, d.name))) for k, d in doers.items()}
    with db.connection() as con, con.transaction():
        for k in rows.keys() | doers.keys():
            r = rows.get(k)
            if k not in doers:  # no longer in a sheet: what a person typed stays, and a text of a doer who is there (for the locked weeks)
                if r["person"] and (k[0], ds.normal_doer(r["person"])) in there:
                    continue
                if r["emp_by"] == AUTO or r["person"]:
                    con.execute("UPDATE dept_doers SET person='', emp_id=CASE WHEN emp_by=%s THEN '' ELSE emp_id END, emp_by=CASE WHEN emp_by=%s THEN '' ELSE emp_by END "
                                "WHERE department_id=%s AND doer_key=%s", (AUTO, AUTO, *k))
                continue
            said = r and (r["emp_by"] in (NOBODY, APART) or r["emp_by"] == BY_PERSON and r["emp_id"])
            by = r["emp_by"] if said else AUTO if found[k].code else ""
            want = (found[k].code, by, shown.get(k, ""))
            if want != ((r["emp_id"], r["emp_by"], r["person"]) if r else ("", "", "")):
                con.execute("INSERT INTO dept_doers (department_id, doer_key, doer, emp_id, emp_by, person, updated_at) VALUES (%s,%s,%s,%s,%s,%s,%s) "
                            "ON CONFLICT (department_id, doer_key) DO UPDATE SET emp_id=EXCLUDED.emp_id, emp_by=EXCLUDED.emp_by, person=EXCLUDED.person",
                            (*k, doers[k].name, *want, now))
        con.execute("DELETE FROM dept_doers WHERE phone='' AND email='' AND emp_id='' AND emp_by='' AND person=''")
        for r in con.execute("SELECT DISTINCT department_id, doer, written FROM warehouse.dept_stage_jobs").fetchall():
            text = r["written"] or r["doer"]
            name = shown.get((r["department_id"], ds.normal_doer(text)), text)
            if name != r["doer"]:
                con.execute("UPDATE warehouse.dept_stage_jobs SET doer=%s, written=%s WHERE department_id=%s AND doer=%s AND written=%s",
                            (name, "" if name == text else text, r["department_id"], r["doer"], r["written"]))
                changed.add(r["department_id"])
    return changed


def as_shown(dept_id: str, text: str, names: dict[tuple[str, str], str]) -> tuple[str, str]:
    """(doer, written) of a job just read. `names`: `joined`."""
    name = names.get((dept_id, ds.normal_doer(text)), text)
    return name, "" if name == text else text


def find(dept_ids: Iterable[str], doer: str) -> dict[str, str]:
    """The doer that a person means, by department, as it is shown there: also by another way to write the name, the full name or the
    employee ID. A department without that doer is left out."""
    dept_ids, key = list(dept_ids), ds.normal_doer(doer)
    names: dict[str, dict[str, str]] = defaultdict(dict)
    for r in db.rows("SELECT department_id, doer FROM warehouse.dept_stage_jobs WHERE department_id = ANY(%s) "
                     "GROUP BY 1, 2 ORDER BY COUNT(*) DESC, 2", (dept_ids,)):  # as most cells write it
        if k := ds.normal_doer(r["doer"]):
            names[r["department_id"]].setdefault(k, " ".join(r["doer"].split()))
    rows, out = _rows(dept_ids), {}
    codes = {e.code for e in employees().values() if key in (e.code.casefold(), ds.normal_doer(e.name))}
    for d in dept_ids:
        there = names[d]
        k = ds.normal_doer(rows[d, key]["person"]) if (d, key) in rows and rows[d, key]["person"] else key
        if k not in there:
            who = fe.called(doer)
            same = {ds.normal_doer(r["person"]) or t for (at, t), r in rows.items() if at == d and r["emp_id"] in codes} if codes else \
                {t for t, name in there.items() if fe.called(name) == who} if who.kind == fe.PERSON else set()
            same &= there.keys()
            k = same.pop() if len(same) == 1 else ""
        if k:
            out[d] = there[k]
    return out


def is_doer(dept_ids: Iterable[str], doer: str | None):
    """A test for the jobs of a doer: is_doer(...)(department id, a job's doer). No doer: every job."""
    if not doer:
        return lambda dept, name: True
    keys = {d: ds.normal_doer(n) for d, n in find(dept_ids, doer).items()}
    return lambda dept, name: dept in keys and ds.normal_doer(name) == keys[dept]


def employee_of(dept_id: str, doer: str) -> dict | None:
    """The employee behind a shown name."""
    key = ds.normal_doer(doer)
    code = next((r["emp_id"] for (_, k), r in _rows([dept_id]).items() if r["emp_id"] and (ds.normal_doer(r["person"]) or k) == key), "")
    return brief(employees().get(code)) if code else None


# ---- what is left to a person ----------------------------------------------------------------------

GONE = "gone"  # a person gave this employee ID, and the list no longer has it


def overview(only: set[str] | None = None) -> dict:
    """The list, how many doers are tied to an employee, and the names nobody is known for, those with the most jobs first. One
    name in several departments is one question. `only`: departments; None = all."""
    departments, people, rows, doers, found = _look()
    mine = {k: d for k, d in doers.items() if only is None or k[0] in only}
    groups: dict = defaultdict(list)
    for k, d in mine.items():
        f, code = found[k], found[k].code
        if code and (not people or code in people) or f.told and not code:
            continue
        who = fe.called(d.name, fe.order(departments, k[0]))
        groups[(k, who) if d.alone or code else (who, tuple(sorted(f.options))) if who.kind == fe.PERSON else d.name.casefold()].append((k, d, f))
    out = []
    for some in groups.values():
        some.sort(key=lambda x: -x[1].jobs)
        f = some[0][2]
        out.append({"names": sorted({d.name for _, d, _ in some}, key=str.casefold), "kind": GONE if f.code else f.kind, "code": f.code, "jobs": sum(d.jobs for _, d, _ in some),
                    "places": [{"department_id": k[0], "department": departments[k[0]], "doer": d.name, "jobs": d.jobs} for k, d, _ in some],
                    "options": [brief(people[c]) for c in f.options]})
    out.sort(key=lambda o: (o["kind"] in (fe.ROLE, fe.SEVERAL), -o["jobs"]))
    persons = {k: (k[0], ds.normal_doer(rows.get(k, {}).get("person", "")) or k[1]) for k in mine}  # several texts can be one doer
    return {"list": store.get_setting(LIST_KEY, None), "doers": len(set(persons.values())),
            "tied": len({persons[k] for k in mine if found[k].code and (not people or found[k].code in people)}), "open": out}


def say(doers: list[tuple[str, str]], code: str | None, by: str, apart: bool = False) -> None:
    """A person says who these doers ((department id, text in the sheet)) are: an employee ID, "" = nobody of the list; or, `apart`,
    that a doer is not the one of the same name. `settle` puts it into the jobs."""
    code = "" if apart else code_of(code or "")
    named = _named()
    keys = [(d, ds.normal_doer(n)) for d, n in doers]
    if missing := next((n for (d, n), k in zip(doers, keys) if k not in named), None):
        raise ValueError(f"'{str(missing)[:60]}' is not a doer in this department's sheets.")
    how = APART if apart else BY_PERSON if code else NOBODY
    with db.connection() as con, con.transaction():
        for k in keys:
            con.execute("INSERT INTO dept_doers (department_id, doer_key, doer, emp_id, emp_by, updated_by, updated_at) VALUES (%s,%s,%s,%s,%s,%s,%s) "
                        "ON CONFLICT (department_id, doer_key) DO UPDATE SET emp_id=EXCLUDED.emp_id, emp_by=EXCLUDED.emp_by, "
                        "updated_by=EXCLUDED.updated_by, updated_at=EXCLUDED.updated_at", (*k, named[k][0], code, how, by, time.time()))


def texts(dept_id: str, doer: str) -> list[str]:
    """All ways the sheets write a shown doer."""
    key, rows = ds.normal_doer(doer), _rows([dept_id])
    return [name for (d, k), (name, _) in _named().items() if d == dept_id and (ds.normal_doer(rows.get((d, k), {}).get("person", "")) or k) == key]
