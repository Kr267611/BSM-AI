"""Reminders: a ready WhatsApp message for each doer with late jobs, and one for the HOD with the jobs late longest.

BSM AI only writes them. A person opens one in WhatsApp and presses Send there; who opened it and when is kept.
"""

import re
import time
import uuid

from . import db, departments, dept_score as ds, fms_doers, fms_people, store

HEAD_DAYS = 3    # a job this many days late also goes to the HOD
MAX_LINES = 10   # jobs written out in one message
TEXT_KEY = "fms_reminder_text"
MAX_TEXT = 1500
DEFAULT_TEXT = {
    "doer": "Hello {name}, {count} of your FMS jobs are late:\n{jobs}\nPlease finish them and fill in the Actual date, "
            "or reply with the reason.",
    "head": "Hello {name}, {count} FMS jobs in {department} are " + str(HEAD_DAYS) + " days late or more:\n{jobs}\n"
            "Please follow up with the doers.",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS dept_reminders (id TEXT PRIMARY KEY, department_id TEXT, kind TEXT, name_key TEXT, day DATE,
    opened_by TEXT, opened_at DOUBLE PRECISION);
CREATE INDEX IF NOT EXISTS dept_reminders_day_idx ON dept_reminders (day, department_id);
"""


def init() -> None:
    db.APP_TABLES.add("dept_reminders")
    with db.connection() as con:
        con.execute(SCHEMA)


# ---- the text (pure) -------------------------------------------------------------------------

def lines(jobs: list[dict], with_doer: bool = False) -> str:
    """The jobs as a numbered list, longest late first."""
    jobs = sorted(jobs, key=lambda j: -j["delay_days"])
    out = []
    for i, j in enumerate(jobs[:MAX_LINES], 1):
        key = ", ".join(p for p in j["row_key"].split("|") if p)
        who = f", {j['doer'].strip() or 'no doer'}" if with_doer else ""
        days = "1 day" if j["delay_days"] == 1 else f"{j['delay_days']} days"
        out.append(f"{i}. {j['system']}, {j['stage']}{f' ({key})' if key else ''}{who}: {days} late")
    if len(jobs) > MAX_LINES:
        out.append(f"and {len(jobs) - MAX_LINES} more")
    return "\n".join(out)


def fill(template: str, values: dict[str, str]) -> str:
    """Put the values into {name}-style places, in one pass: a value or an unknown {word} is left exactly as it is."""
    return re.sub(r"\{(\w+)\}", lambda m: values.get(m[1], m[0]), template)


# ---- wording -----------------------------------------------------------------------------------

def texts() -> dict:
    return {**DEFAULT_TEXT, **store.get_setting(TEXT_KEY, {})}


def save_texts(doer: str, head: str) -> dict:
    """Empty = back to the built-in wording."""
    out = {}
    for kind, text in (("doer", doer), ("head", head)):
        text = str(text or "").strip()
        if not text:
            continue
        if "{jobs}" not in text:
            raise ValueError("The message needs {jobs}, where the list of late jobs goes.")
        if len(text) > MAX_TEXT:
            raise ValueError(f"Keep the message under {MAX_TEXT} characters.")
        out[kind] = text
    store.set_setting(TEXT_KEY, out)
    return texts()


# ---- today's messages ---------------------------------------------------------------------------

def _opened(day) -> dict[tuple[str, str, str], dict]:
    rows = db.rows("SELECT * FROM dept_reminders WHERE day=%s ORDER BY opened_at", (day,))
    return {(r["department_id"], r["kind"], r["name_key"]): {"by": r["opened_by"], "at": r["opened_at"]} for r in rows}


def listing(only: set[str] | None = None) -> dict:
    today = departments._today()
    wording, opened = texts(), _opened(today)
    out = []
    for d in (d for d in departments.list_departments() if only is None or d["id"] in only):
        late = departments._late(d["id"], today)
        saved, head = fms_doers.contacts(d["id"]), fms_doers.head(d["id"])
        groups: dict[str, list[dict]] = {}
        for j in late:
            if ds.normal_doer(j["doer"]):
                groups.setdefault(ds.normal_doer(j["doer"]), []).append(j)

        def message(kind: str, key: str, name: str, phone: str, jobs: list[dict]) -> dict:
            text = fill(wording[kind], {"name": name or "HOD", "count": str(len(jobs)), "department": d["name"],
                                        "jobs": lines(jobs, with_doer=kind == "head")})
            return {"kind": kind, "name": name, "phone": phone, "jobs": len(jobs), "text": text,
                    "oldest_days": max(j["delay_days"] for j in jobs), "opened": opened.get((d["id"], kind, key))}

        messages = [message("doer", k, " ".join(g[0]["doer"].split()), saved.get(k, {}).get("phone", ""), g)
                    for k, g in groups.items()]
        messages.sort(key=lambda m: (-m["oldest_days"], -m["jobs"], m["name"].casefold()))
        old = [j for j in late if j["delay_days"] >= HEAD_DAYS]
        if old:
            messages.insert(0, message("head", "", head["name"], head["phone"], old))
        out.append({"id": d["id"], "name": d["name"], "messages": messages, "unread": departments.unread(d["id"]),
                    "no_doer": sum(1 for j in late if not ds.normal_doer(j["doer"]))})
    return {"today": today.isoformat(), "head_days": HEAD_DAYS, "texts": wording, "departments": out}


def opened(dept_id: str, kind: str, name: str, by: str) -> None:
    departments._department(dept_id)
    if kind not in DEFAULT_TEXT:
        raise ValueError("kind must be doer or head")
    key = ds.normal_doer(fms_people.find([dept_id], name).get(dept_id, name)) if kind == "doer" else ""
    db.execute("INSERT INTO dept_reminders VALUES (%s,%s,%s,%s,%s,%s,%s)",
               (uuid.uuid4().hex[:12], dept_id, kind, key, departments._today(), by, time.time()))


def forget(dept_id: str) -> None:
    db.execute("DELETE FROM dept_reminders WHERE department_id=%s", (dept_id,))
