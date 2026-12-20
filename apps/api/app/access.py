"""People and what each may do: the Access page (admins) and the checks behind every route and chat tool. People sign
in with Google (google_login.py); only those listed here get in.

Admins come from ADMIN_EMAILS and always have everything. Everyone else is a row in `accounts`, made by an admin: a
level per module ("view" or "edit", a missing module is no access) and, for FMS, the departments they see.
"""

import json
import re
import time
from contextvars import ContextVar
from dataclasses import dataclass, field

from psycopg import errors

from . import auth, db, store

VIEW, EDIT = "view", "edit"
ON_OFF, VIEW_ONLY, BOTH = (VIEW,), (VIEW,), (VIEW, EDIT)
MODULES: dict[str, tuple[str, ...]] = {
    "chat": ON_OFF, "company_data": ON_OFF, "fms": BOTH, "connectors": BOTH, "skills": BOTH, "bots": BOTH,
    "drive_changes": BOTH, "saved_reports": BOTH, "reports": BOTH, "memory": BOTH, "models": BOTH, "usage": VIEW_ONLY,
    "logs": BOTH, "chrome": ON_OFF, "computer": ON_OFF, "phone": ON_OFF,
    "auto_mode": ON_OFF}  # may switch chat to Auto: some writes run without a card (Tool.auto)
ALL_DEPARTMENTS = "*"
# People who signed in with Google before the panel existed, added once at the first start.
FIRST_START = {"chat": VIEW, "saved_reports": EDIT, "drive_changes": EDIT}

EMAIL = re.compile(r"[^@\s,;<>\"']{1,64}@[a-z0-9-]+(\.[a-z0-9-]+)+")
NO_ACCESS = "You don't have access to this. Ask your admin."

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (email TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1, modules TEXT NOT NULL DEFAULT '{}', departments TEXT NOT NULL DEFAULT '[]',
    updated_by TEXT NOT NULL DEFAULT '', created_at DOUBLE PRECISION, updated_at DOUBLE PRECISION);
"""


class AccessError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


@dataclass(frozen=True)
class Person:
    email: str
    admin: bool = False
    modules: dict[str, str] = field(default_factory=dict)
    departments: tuple[str, ...] = ()

    def can(self, module: str, level: str = VIEW) -> bool:
        if module not in MODULES:
            return False
        has = self.modules.get(module)
        return self.admin or has == EDIT or (has == VIEW and level == VIEW)

    @property
    def all_departments(self) -> bool:
        return self.admin or (self.can("fms") and ALL_DEPARTMENTS in self.departments)

    def sees(self, dept_id: str) -> bool:
        return self.all_departments or (self.can("fms") and dept_id in self.departments)


FULL = Person("", admin=True)  # no login set up, the setup password, and the server's own checks
SYSTEM = Person("", modules={"chat": VIEW, "company_data": VIEW})  # scheduled reports: their result is shared
NOBODY = Person("")
# Who the running request or chat is for. Set by the login check and by orchestrator.run; code that forgets to set it gets
# nothing, not everything.
CURRENT: ContextVar[Person] = ContextVar("access_person", default=NOBODY)


def sql_level(who: Person) -> str | None:
    """Which database login this person's SQL runs as: None = none, "basic" = without FMS tables, "full" = all."""
    if not who.can("company_data"):
        return None
    return "full" if who.all_departments else "basic"


def can_run_sql(who: Person, sql: str) -> bool:
    """May they see a result that came from this SQL (a saved report, an alert)?"""
    level = sql_level(who)
    if not level or not str(sql or "").strip():
        return False
    return level == "full" or not (db.hides_names(sql) or db.mentions(sql, db.CLOSED))


def clean_email(email: str) -> str:
    return str(email or "").strip().lower()


def init() -> None:
    db.APP_TABLES.add("accounts")  # the AI's SQL tool must never read these
    with db.connection() as con:
        con.execute(SCHEMA)
        if con.execute("SELECT 1 FROM settings WHERE key='accounts_imported'").fetchone():
            return
        now = time.time()
        con.execute("INSERT INTO accounts (email, name, modules, created_at, updated_at) "
                    "SELECT lower(email), COALESCE(name, ''), %s, %s, %s FROM users ON CONFLICT (email) DO NOTHING",
                    (json.dumps(FIRST_START), now, now))
        con.execute("INSERT INTO settings (key, value) VALUES ('accounts_imported', 'true')")


# ---- reading ------------------------------------------------------------------------

def _row(email: str) -> dict | None:
    found = store.rows("SELECT * FROM accounts WHERE email=%s", (email,))
    return found[0] if found else None


def _person(row: dict) -> Person:
    modules = {m: lv for m, lv in json.loads(row["modules"]).items() if lv in MODULES.get(m, ())}
    return Person(row["email"], False, modules, tuple(json.loads(row["departments"])))


def person(email: str) -> Person | None:
    """Who this is and what they may do right now. None = not in the list, or disabled."""
    email = clean_email(email)
    if not email:
        return None
    if email in auth.admin_emails():
        return Person(email, admin=True)
    row = _row(email)
    return _person(row) if row and row["active"] else None


def for_token(token: str) -> Person | None:
    """The person behind a login token, as of now. None = sign in again."""
    if not auth.enabled():
        return Person(auth.token_user(token) or "", admin=True) if token else FULL
    email = auth.token_user(token) if token else None
    if email is None:
        return None
    if not email:
        return FULL if auth.shared_login_allowed() else None
    return person(email)


def refresh() -> Person | None:
    """CURRENT read again from the database, for long chat answers; the caller sets it (a thread can't set it for the
    chat). None = not in the list any more, or disabled."""
    cur = CURRENT.get()
    return person(cur.email) if cur.email and auth.enabled() else cur


def name_of(email: str) -> str:
    """The name from Google, or the one the admin typed."""
    email = clean_email(email)
    found = store.rows("SELECT name FROM users WHERE email=%s UNION ALL SELECT name FROM accounts WHERE email=%s", (email, email))
    return next((r["name"].strip() for r in found if (r["name"] or "").strip()), "")


def people() -> list[dict]:
    """The list on the Access page: admins first, then by name."""
    admins = auth.admin_emails()
    users = {u["email"]: u for u in store.rows("SELECT email, name, last_login FROM users")}
    accounts = {a["email"]: a for a in store.rows("SELECT * FROM accounts")}
    out = []
    for email in admins | accounts.keys():
        a, u = accounts.get(email) or {}, users.get(email) or {}
        admin = email in admins
        out.append({"email": email, "name": a.get("name") or u.get("name") or "", "admin": admin,
                    "active": admin or bool(a["active"]),
                    "modules": {} if admin else dict(_person(a).modules),
                    "departments": [] if admin else json.loads(a["departments"]),
                    "last_login": u.get("last_login"), "updated_by": a.get("updated_by", ""),
                    "updated_at": a.get("updated_at")})
    return sorted(out, key=lambda p: (not p["admin"], (p["name"] or p["email"]).lower()))


# ---- changing (admins) ----------------------------------------------------------------

def _clean_access(modules: dict, departments: list) -> tuple[str, str]:
    modules = {m: lv for m, lv in dict(modules or {}).items() if lv}
    for m, lv in modules.items():
        if m not in MODULES:
            raise AccessError(400, f"Unknown module '{m}'.")
        if lv not in MODULES[m]:
            raise AccessError(400, f"'{lv}' is not a level of '{m}'.")
    departments = list(dict.fromkeys(str(d) for d in departments or [] if d)) if "fms" in modules else []
    if "fms" in modules and not departments:
        raise AccessError(400, "Pick at least one department for FMS.")
    return json.dumps(modules), json.dumps([ALL_DEPARTMENTS] if ALL_DEPARTMENTS in departments else departments)


def _clean_name(name: str) -> str:
    name = " ".join(str(name or "").split())[:80]
    if not name:
        raise AccessError(400, "Give the person's name.")
    return name


def create(email: str, name: str, modules: dict, departments: list, by: str) -> dict:
    email, name = clean_email(email), _clean_name(name)
    if not EMAIL.fullmatch(email):
        raise AccessError(400, "That is not a valid email address.")
    if email in auth.admin_emails():
        raise AccessError(409, "This person is an admin already.")
    mods, depts = _clean_access(modules, departments)
    now = time.time()
    try:
        store.execute("INSERT INTO accounts (email, name, modules, departments, updated_by, created_at, updated_at) "
                      "VALUES (%s,%s,%s,%s,%s,%s,%s)", (email, name, mods, depts, by, now, now))
    except errors.UniqueViolation as e:
        raise AccessError(409, "This email is in the list already.") from e
    return next(p for p in people() if p["email"] == email)


def _editable(email: str) -> dict:
    if clean_email(email) in auth.admin_emails():
        raise AccessError(409, "Admins are set on the server (ADMIN_EMAILS) and can't be changed here.")
    row = _row(clean_email(email))
    if not row:
        raise AccessError(404, "This person is not in the list.")
    return row


def update(email: str, *, name: str | None = None, modules: dict | None = None, departments: list | None = None,
           active: bool | None = None, by: str) -> dict:
    row, now = _editable(email), time.time()
    if modules is not None or departments is not None:
        mods, depts = _clean_access(json.loads(row["modules"]) if modules is None else modules,
                                    json.loads(row["departments"]) if departments is None else departments)
    else:
        mods, depts = row["modules"], row["departments"]
    store.execute("UPDATE accounts SET name=%s, modules=%s, departments=%s, active=%s, updated_by=%s, "
                  "updated_at=%s WHERE email=%s",
                  (row["name"] if name is None else _clean_name(name), mods, depts,
                   row["active"] if active is None else int(active), by, now, row["email"]))
    return next(p for p in people() if p["email"] == row["email"])
