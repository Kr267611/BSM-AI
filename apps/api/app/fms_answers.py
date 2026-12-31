"""The questions about every connected FMS and checklist (fms_questions) with people's answers: which are open, saving an answer,
and what it changes: the layout that the score is counted with, and the system's skill that the chat reads."""

import asyncio
import json
import time

from . import db, departments, dept_score as ds, fms_doers, fms_people, fms_questions as fq, store

SCHEMA = """
CREATE TABLE IF NOT EXISTS dept_answers (system_id TEXT NOT NULL, key TEXT NOT NULL, tab TEXT NOT NULL DEFAULT '',
    stage TEXT NOT NULL DEFAULT '', topic TEXT NOT NULL, value TEXT NOT NULL, answered_by TEXT NOT NULL DEFAULT '',
    answered_at DOUBLE PRECISION, PRIMARY KEY (system_id, key));
"""
NOT_CONNECTED = "Connect this system first: the questions are about the stages found in its sheet"
NOT_READ = "BSM AI has not read this sheet since questions were added. Refresh the system, then answer."
MAX_ANSWERS = 300  # saved in one go


def init() -> None:
    db.APP_TABLES.add("dept_answers")
    with db.connection() as con:
        con.execute(SCHEMA)


def _parts(s: dict) -> list[tuple[str, dict]]:
    """The counted tabs with their layouts as saved. departments.counted may rename a stage; a question keeps to the saved name."""
    if not s["layout"]:
        return []
    first = json.loads(s["layout"])
    return [(s["tab"], {k: v for k, v in first.items() if k != "more"}), *((m["tab"], m["layout"]) for m in first.get("more", []))]


def _saved(system_id: str) -> dict[str, dict]:
    return {r["key"]: r for r in db.rows("SELECT * FROM dept_answers WHERE system_id=%s", (system_id,))}


def _values(saved: dict[str, dict]) -> dict[str, dict]:
    return {k: json.loads(r["value"]) for k, r in saved.items()}


def _known(system_ids: list[str]) -> dict[str, dict]:
    """What the last reads of these systems' sheets found, by system id."""
    return {r["system_id"]: r for r in db.rows("SELECT system_id, sheet, extra, cols FROM dept_methods WHERE system_id = ANY(%s)", (system_ids,))}


def _with_id(department_ids: list[str]) -> dict[str, set[str]]:
    """The doers with an employee ID, or of whom a person said that they have none, by department."""
    out: dict[str, set[str]] = {}
    for r in db.rows("SELECT department_id, doer_key FROM dept_doers WHERE (emp_id<>'' OR emp_by=%s) AND department_id = ANY(%s)",
                     (fms_people.NOBODY, department_ids)):
        out.setdefault(r["department_id"], set()).add(r["doer_key"])
    return out


def _asked(s: dict, known: dict | None, saved: dict[str, dict], people: set[str]) -> tuple[list[dict], dict[str, list[dict]]]:
    """A system's questions, each with its answer in words ("" when open), and the columns of each tab. `people`: the doers of its
    department with an employee ID."""
    known = known or {}
    looked, extra = json.loads(known.get("cols") or "{}"), json.loads(known.get("extra") or "{}")
    methods = {p["tab"]: p for p in json.loads(known.get("sheet") or "[]")}
    cols, asked, doers = {t: x["columns"] for t, x in looked.items()}, [], []
    for tab, layout in _parts(s):
        if tab in cols:
            asked += fq.questions(tab, layout, cols[tab], plans=(extra.get("plans") or {}).get(tab), method=methods.get(tab), rules=extra.get("rules"),
                                  seen=looked[tab]["work"])
            doers += looked[tab]["work"]["doers"]
    told = {ds.normal_doer(v["of"]) for v in _values(saved).values() if "of" in v}  # asked here: stays in the list with its answer
    if asked:
        asked += fq.person_questions(doers, people - told)
        asked.append(fq.last_question())
    for q in asked:
        mine, there = saved.get(q["key"]), cols.get(q["tab"], [])
        value = json.loads(mine["value"]) if mine else None
        q.update(value=value, answer=fq.say(q["kind"], value, there), guess_text=fq.say(q["kind"], q["guess"], there),
                 by=mine["answered_by"] if mine else "", at=mine["answered_at"] if mine else None)
    fq.mark(asked)
    return asked, cols


def _counts(asked: list[dict]) -> dict:
    """open: a person has to answer; sure: BSM AI goes by what it understood; answered: people said so."""
    return {"open": sum(1 for q in asked if q["open"]), "answered": sum(1 for q in asked if q["answer"] and not q["optional"]),
            "sure": sum(1 for q in asked if q["guess"] and not q["answer"] and not q["open"])}


def of_system(system_id: str) -> dict:
    """Everything the panel and the chat need to ask about one system. "ready" False: nothing to ask yet, "note" says why."""
    s = departments._system(system_id)
    asked, cols = _asked(s, _known([system_id]).get(system_id), _saved(system_id), _with_id([s["department_id"]]).get(s["department_id"], set()))
    return {"system_id": s["id"], "system": s["name"], "ready": bool(asked), "note": "" if asked else NOT_READ if s["layout"] else NOT_CONNECTED,
            "questions": asked, "columns": cols, **_counts(asked)}


def overview(only: set[str] | None = None) -> dict:
    """The connected systems with how many questions are open in each, those with the most first. `only`: departments, None = all."""
    names = {d["id"]: d["name"] for d in departments.list_departments()}
    mine = [s for s in db.rows("SELECT * FROM dept_systems WHERE status=%s ORDER BY added_at", (departments.ROLL_OUT,))
            if only is None or s["department_id"] in only]
    systems = [s for s in mine if s["kind"] == "fms" and s["layout"]]
    people = _with_id(list(names))
    known = _known([s["id"] for s in systems])
    saved: dict[str, dict] = {}
    for r in db.rows("SELECT * FROM dept_answers WHERE system_id = ANY(%s)", ([s["id"] for s in systems],)):
        saved.setdefault(r["system_id"], {})[r["key"]] = r
    out = []
    for s in systems:
        asked, _ = _asked(s, known.get(s["id"]), saved.get(s["id"], {}), people.get(s["department_id"], set()))
        if asked:
            out.append({"system_id": s["id"], "system": s["name"], "department": names[s["department_id"]],
                        "is": fq.in_words(asked, len({x["name"] for _, p in _parts(s) for x in p["stages"]}), len(departments.counted_tabs(s))), **_counts(asked)})
    out.sort(key=lambda x: -x["open"])
    return {"systems": out, "open": sum(x["open"] for x in out), "waiting": sum(1 for x in out if x["open"]),
            "not_connected": sum(1 for s in mine if departments._state(s) == "setup_baaki")}


# ---- what the answers change ----------------------------------------------------------------------------------

def settle(s: dict, read: list[dict]) -> dict:
    """The system with people's answers in its layout. `read`: its tabs as just read ({"tab", "fits", "columns"}). An answer about a
    column that is no longer there is forgotten, so it is asked again. Nothing changes when a tab lost its stages."""
    if not s["layout"] or not all(r["fits"] for r in read) or not (answers := _values(_saved(s["id"]))):
        return s
    cols, parts, changed = {r["tab"]: r["columns"] for r in read}, [], {}
    for tab, layout in _parts(s):
        new, moved = fq.apply(tab, layout, cols.get(tab) or [], answers) if cols.get(tab) else (layout, {})
        parts.append({"tab": tab, "layout": new})
        changed.update(moved)
    layout = json.dumps(departments.fms_tabs.layout_of(parts))
    same = json.loads(layout) == json.loads(s["layout"])
    with db.connection() as con, con.transaction():
        if not same and not con.execute("UPDATE dept_systems SET layout=%s WHERE id=%s AND layout=%s RETURNING id", (layout, s["id"], s["layout"])).fetchone():
            return s  # set up again meanwhile: the next read settles it
        for k, value in changed.items():
            if value is None:
                con.execute("DELETE FROM dept_answers WHERE system_id=%s AND key=%s", (s["id"], k))
            else:
                con.execute("UPDATE dept_answers SET value=%s WHERE system_id=%s AND key=%s", (json.dumps(value), s["id"], k))
    return s if same else {**s, "layout": layout}


def section(system_id: str) -> str:
    return fq.section(of_system(system_id)["questions"])


def write_skill(system_id: str) -> None:
    """Put the answers into the system's skill. Only their own section changes, so a text that an admin edited stays."""
    sid = departments.skill_id(system_id)
    if (skill := store.get_skill(sid)) and (text := fq.with_section(skill["content"], section(system_id))) != skill["content"]:
        db.execute("UPDATE skills SET content=%s, updated_at=%s WHERE id=%s AND content=%s", (text, time.time(), sid, skill["content"]))


def checked(system_id: str, answers: list[dict]) -> list[dict]:
    """These answers ({"key", "value"}) as they would be saved: the question with "new" (the value) and "new_text". ValueError
    says what is wrong; then none of them is saved."""
    now = of_system(system_id)
    if not now["ready"]:
        raise ValueError(now["note"])
    if not answers or len(answers) > MAX_ANSWERS:
        raise ValueError(f"Give 1 to {MAX_ANSWERS} answers")
    asked, out = {q["key"]: q for q in now["questions"]}, {}
    dept_id = departments.department_of(system_id)
    for a in answers:
        q = asked.get(str(a.get("key") or ""))
        if not q:
            raise ValueError("This question is no longer asked: the sheet or its setup changed. Open the questions again.")
        cols = now["columns"].get(q["tab"], [])
        try:
            value = fq.clean(q["kind"], a.get("value"), cols, q.get("choices"))
            if q["kind"] == fq.PERSON:
                value["of"] = q["word"]
                if value["emp_id"]:
                    fms_doers.check_id(dept_id, value["name"], value["emp_id"])
        except ValueError as e:
            raise ValueError(f"{q['stage'] or q.get('word') or 'The whole system'}, {fq.NAMES[q['topic']]}: {e}") from e
        out[q["key"]] = {**q, "new": value, "new_text": fq.say(q["kind"], value, cols)}
    ids: dict[str, str] = {}
    for q in out.values():
        if q["kind"] == fq.PERSON and q["new"]["emp_id"] and ids.setdefault(ds.normal_doer(q["new"]["name"]), q["new"]["emp_id"]).casefold() != q["new"]["emp_id"].casefold():
            raise ValueError(f"{q['new']['name']} has two employee IDs here. If they are two people, write their names so that they differ.")
    values = {**{k: q["value"] for k, q in asked.items() if q["value"]}, **{k: q["new"] for k, q in out.items()}}
    for tab, layout in _parts(departments._system(system_id)):
        if why := fq.clash(tab, layout, values):
            raise ValueError(why)
    return list(out.values())


def _save(system_id: str, answers: list[dict], by: str) -> tuple[dict, bool]:
    """Save them; the system as it is then, and whether its sheet has to be read again for its score."""
    new = checked(system_id, answers)
    with db.connection() as con, con.transaction():
        for q in new:
            con.execute("INSERT INTO dept_answers (system_id, key, tab, stage, topic, value, answered_by, answered_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) "
                        "ON CONFLICT (system_id, key) DO UPDATE SET value=EXCLUDED.value, answered_by=EXCLUDED.answered_by, answered_at=EXCLUDED.answered_at",
                        (system_id, q["key"], q["tab"], q["stage"], q["topic"], json.dumps(q["new"]), by, time.time()))
    before = departments._system(system_id)
    for q in new:
        if q["kind"] == fq.PERSON and q["new"]["emp_id"]:
            fms_doers.save_id(before["department_id"], q["new"]["name"], q["new"]["emp_id"], by)
    looked = json.loads(_known([system_id])[system_id]["cols"] or "{}")
    after = settle(before, [{"tab": t, "fits": True, "columns": x["columns"]} for t, x in looked.items()])
    write_skill(system_id)
    again = _counted_by(before) != _counted_by(after)
    if not again and any(q["kind"] == fq.PERSON for q in new):  # a new ID can make two names one person
        departments.settle_people()
    return after, again


def _counted_by(s: dict) -> list:
    """What of a layout the jobs and their doers depend on."""
    return [[layout.get("people") or {}, *((x["plan_col"], x["actual_col"], x["doer"], x["doer_col"], x.get("doer_rules") or []) for x in layout["stages"])]
            for _, layout in _parts(s)]


async def answer(system_id: str, answers: list[dict], by: str) -> dict:
    """Save answers, count the system again where they change it, and give back its questions. "refresh": what reading it said."""
    system, again = await asyncio.to_thread(_save, system_id, answers, by)
    refresh = await departments.first_read(system["id"]) if again else None
    return {**await asyncio.to_thread(of_system, system_id), "saved": len(answers), "refresh": refresh}
