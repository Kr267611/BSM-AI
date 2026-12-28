"""What BSM AI asks about a connected FMS, checklist or task list, and what an answer changes. Pure: no database, no Google.

For every tab: which of the three it is, and whether its stages get their Actual dates one by one or all together at the end.
For every stage: which column is its Plan and its Actual date, who does it, on which condition someone else does it, and what
its Plan date is counted from. For the sheet: every status the Rules tab does not have, every stage without an Actual column. For every doer without an employee ID:
which person that is; a doer is a person, never a role such as HOD.
BSM AI's own reading of the sheet is the guess, and it goes by that; "why" says what is unusual about it. A person is asked only what the
score can't be counted without and the sheet does not say (`mark`); everything else is there to correct. An answer about columns or doers changes the layout that the score is counted with (`apply`); every
answer goes into the system's skill (`section`).
"""

import hashlib
import re

from . import dept_score as ds, fms_layout as fl, fms_method
from .fms_layout import _cell, _text

COLUMN, DOER, RULE, TEXT, CHOICE, PERSON = "column", "doer", "rule", "text", "choice", "person"  # kinds of answer
KINDS = {"kind": CHOICE, "together": CHOICE, "person": PERSON, "plan": COLUMN, "actual": COLUMN, "doer": DOER, "rule": RULE, "from": TEXT, "no_actual": TEXT, "status": TEXT, "other": TEXT}
CHOICES = {"kind": {"fms": "FMS: every row goes through stages", "checklist": "Checklist: the same tasks again and again",
                    "tasks": "Task list: single tasks, each done once"},
           "together": {"each": "Each stage gets its own date when it is done", "all": "All stages get it together, when the whole work is done"}}
NAMES = {"kind": "What it is", "together": "Actual dates", "person": "Doer", "plan": "Plan column", "actual": "Actual column", "doer": "Doer", "rule": "Another doer on a condition", "from": "Plan date",
         "no_actual": "How to tell that it is done", "status": "Status", "other": "Also"}
SECTION = "## Questions answered by people"
SEVERAL = re.compile(r"\s(?:or|and|ya|aur)\s|[/&,+]", re.I)  # "Asha / Ramesh": who of them?
ROLE = re.compile(r"\b(?:hod|pc|ea|md|ceo|owner|master|manager|head|incharge|in-charge|supervisor|team|dept|department|staff|store|accounts?|admin|"
                  r"accountant|operator|executive|coordinator|doer|office|party|vendor|hr|mis|crm|qc|security|all)\b", re.I)  # says what someone is, not who
LETTER = re.compile(r"[^\W\d_]")
NEEDED = {"plan", "actual", "doer"}  # topics that the score can't be counted right without
FEW_ROWS = 5         # finished rows needed to tell whether the stages get their dates together
TOGETHER, MIXED = 0.9, 0.2
MAX_DOERS = 60       # listed per system, unclear names first, then those with the most jobs
MAX_COLS = 400
MAX_VALUES = 12    # a column with more different texts is not one to choose a doer by; three of them show what it holds
MAX_STATUSES = 10  # asked per stage
MAX_RULES = 30
MAX_TEXT = 500
MAX_NAME = 80


def key(tab: str, stage: str, topic: str, word: str = "") -> str:
    return hashlib.sha256("\x1f".join((tab, stage, topic, word.casefold())).encode()).hexdigest()[:12]


# ---- what the columns of a tab hold ----------------------------------------------------------------------

def _shown(v) -> str:
    if isinstance(v, (int, float)) and not isinstance(v, bool) and 40000 < v < 60000 and (day := fl.parse_date(v)):
        return day.isoformat()
    return re.sub(r"\.0$", "", _text(v))[:60]


def columns(values: list[list], layout: dict) -> list[dict]:
    """Every column in use: its heading and the texts in it ("few": these are all of them)."""
    h, data = layout["header_row"] - 1, layout["data_row"] - 1
    width = min(MAX_COLS, max((len(r) for r in values[h:]), default=0))
    out = []
    for c in range(width):
        found: dict[str, str] = {}
        for r in range(data, len(values)):
            if text := _shown(_cell(values, r, c)):
                found.setdefault(text.casefold(), text)
                if len(found) > MAX_VALUES:
                    break
        head, few = _text(_cell(values, h, c)), len(found) <= MAX_VALUES
        if head or found:
            out.append({"col": c, "letter": fl.column(c), "head": head, "few": few, "values": list(found.values())[:None if few else 3]})
    return out


def work(jobs: list[ds.StageJob]) -> dict:
    """What the jobs of a tab, as read, say about its doers, and about rows with several planned stages: how many have an Actual
    ("rows"), and in how many of those every planned stage has the same one ("same")."""
    rows: dict[int, list] = {}
    doers: dict[str, dict] = {}
    for j in jobs:
        rows.setdefault(j.row_no, []).append(j.actual)
        if name := ds.normal_doer(j.doer):
            d = doers.setdefault(name, {"name": _text(j.doer), "jobs": 0, "open": 0})
            d["jobs"] += 1
            d["open"] += j.actual is None
    begun = [set(a) for a in rows.values() if len(a) > 1 and any(a)]
    return {"doers": sorted(doers.values(), key=lambda d: -d["jobs"]), "rows": len(begun), "same": sum(1 for a in begun if len(a) == 1)}


def _a_role(name: str) -> bool:
    """Only what someone is ("HOD"); "Rakesh Master" is a person."""
    return not LETTER.search(ROLE.sub("", name))


def _by_col(cols: list[dict]) -> dict[int, dict]:
    return {c["col"]: c for c in cols}


def _name(col: int, cols: list[dict]) -> str:
    head = _by_col(cols).get(col, {}).get("head")
    return f"{fl.column(col)} \"{head}\"" if head else f"{fl.column(col)} (no heading)"


# ---- the questions ----------------------------------------------------------------------------------------

def plan_words(plan: dict | None, when: str) -> str:
    """Where a stage's Plan date comes from, as its formula (fms_method.plans) or the sheet's When row says it."""
    if plan and plan["typed"]:
        return "Typed by hand"
    source = f"From {' and '.join(plan['from'])}" if plan and plan["from"] else ""
    days = plan["days"] if plan else None
    given = f"{days} {'day' if days == 1 else 'days'}" if days else when
    out = " + ".join(x for x in (source, given) if x)
    return f"{out}, {plan['off']} off" if out and plan and plan["off"] else out


def _stage_questions(tab: str, s: dict, cols: list[dict], plan: dict | None, when: str) -> list[dict]:
    heads, name, who = _by_col(cols), s["name"], s["doer"]

    def ask(topic: str, text: str, guess, why: str = "") -> dict:
        return {"key": key(tab, name, topic), "tab": tab, "stage": name, "topic": topic, "kind": KINDS[topic], "ask": text, "guess": guess,
                "why": why, "optional": False}

    def heading(c: int, wanted: re.Pattern, what: str) -> str:
        head, held = heads.get(c, {}).get("head", ""), heads.get(c, {}).get("values", [])
        if wanted.search(head) or 2 * sum(1 for v in held if fl.parse_date(v) or fl.parse_date(v, True)) > len(held):
            return ""
        return (f"Its heading \"{head}\" does not say {what}" if head else f"Column {fl.column(c)} has no heading") + ", and it holds no dates."
    column, several = s["doer_col"], bool(SEVERAL.search(who))
    said = plan_words(plan, when)
    return [
        ask("plan", "Which column is the Plan date?", {"col": s["plan_col"]}, heading(s["plan_col"], fl.PLAN_IN, "Plan")),
        ask("actual", "Which column is the Actual date?", {"col": s["actual_col"]}, heading(s["actual_col"], fl.ACTUAL_IN, "Actual")),
        ask("doer", "Who does this stage?", {"col": column} if column is not None else {"name": who} if who else None,
            "" if who or column is not None else "The sheet names nobody for it."),
        ask("rule", "Does someone else do it on some condition?", {"rules": s.get("doer_rules") or []},
            f"The sheet names more than one: \"{who}\". Who does it when?" if several and column is None and not s.get("doer_rules") else ""),
        ask("from", "What is the Plan date counted from?", {"text": said} if said else None,
            "The dates are typed, no formula says how they are chosen." if plan and plan["typed"] else "" if said else "The sheet does not say it.")]


def _tab_questions(tab: str, layout: dict, seen: dict) -> list[dict]:
    many = len(layout["stages"]) > 1

    def ask(topic: str, text: str, guess: str | None, why: str = "") -> dict:
        return {"key": key(tab, "", topic), "tab": tab, "stage": "", "topic": topic, "kind": CHOICE, "ask": text, "guess": guess and {"choice": guess},
                "why": why, "optional": False, "choices": [{"id": i, "label": label} for i, label in CHOICES[topic].items()]}
    kind = "checklist" if fms_method.is_checklist(layout) else "fms" if many else "tasks"
    out = [ask("kind", "What kind of system is this?", kind, "It has one Plan and Actual, but not the columns of a checklist." if kind == "tasks" else "")]
    if many:
        rows, share = seen.get("rows", 0), seen.get("same", 0) / max(seen.get("rows", 0), 1)
        why = "Too few rows have an Actual date to tell." if rows < FEW_ROWS else \
            f"In {seen['same']} of {rows} rows all stages have the same Actual date." if MIXED <= share < TOGETHER else ""
        out.append(ask("together", "When do the stages get their Actual dates?", None if rows < FEW_ROWS else "all" if share >= TOGETHER else "each", why))
    return out


def person_questions(doers: list[dict], known: set[str]) -> list[dict]:
    """Which person each doer of a system is. `doers`: `work`'s, of all its tabs; `known`: doers with an employee ID (normal_doer)."""
    every: dict[str, dict] = {}
    for d in doers:
        one = every.setdefault(ds.normal_doer(d["name"]), {**d, "jobs": 0, "open": 0})
        one.update(jobs=one["jobs"] + d["jobs"], open=one["open"] + d["open"])
    out = []
    for k, d in sorted(every.items(), key=lambda x: (not _a_role(x[1]["name"]), -x[1]["jobs"])):
        if k in known:
            continue
        name, role = d["name"], _a_role(d["name"])
        why = f"\"{name}\" is a role, not a person." if role else f"\"{name}\" names more than one." if SEVERAL.search(name) else ""
        jobs = f"{d['jobs']} {'job' if d['jobs'] == 1 else 'jobs'}, {d['open']} without an Actual date"
        out.append({"key": key("", "", "person", k), "tab": "", "stage": "", "topic": "person", "word": name, "kind": PERSON, "optional": False,
                    "guess": None if role else {"name": name, "emp_id": ""}, "name": "" if role else name, "ask": f"Who is \"{name}\"? ({jobs})", "why": why})
    return out[:MAX_DOERS]


def questions(tab: str, layout: dict, cols: list[dict], *, plans: list | None = None, method: dict | None = None,
              rules: list[dict] | None = None, seen: dict | None = None) -> list[dict]:
    """The questions about one counted tab, in the order of its stages. `plans`, `method`, `rules`: what fms_method read there;
    `seen`: `work` of its jobs."""
    out, stages = _tab_questions(tab, layout, seen or {}), layout["stages"]
    told = (method or {}).get("stages") or []
    same = [t["name"] for t in told] == [s["name"] for s in stages]
    for i, s in enumerate(stages):
        out += _stage_questions(tab, s, cols, plans[i] if plans and len(plans) == len(stages) else None, told[i]["when"] if same else "")
        for word in fms_method.unruled(told[i], rules or [])[:MAX_STATUSES] if same else []:
            out.append({"key": key(tab, s["name"], "status", word), "tab": tab, "stage": s["name"], "topic": "status", "word": word, "kind": TEXT,
                        "ask": f"Where does the work go after the status \"{word}\"?", "guess": None, "why": "The Rules tab has no line for it.",
                        "optional": False})
    for name in layout.get("left_out") or []:
        out.append({"key": key(tab, name, "no_actual"), "tab": tab, "stage": name, "topic": "no_actual", "kind": TEXT, "guess": None,
                    "ask": "How can one see that this stage is done?", "why": "It has a Plan but no Actual column, so it is not scored.",
                    "optional": False})
    return out


def mark(asked: list[dict]) -> None:
    """Set "open" on the questions that need a person: the score needs it, the sheet does not say it, and nobody has answered."""
    for q in asked:
        q["open"] = q["topic"] in NEEDED and bool(q["why"]) and not q["answer"]


def in_words(asked: list[dict], stages: int, tabs: int) -> str:
    """What the system is, as BSM AI understood it or people corrected it: "FMS, 8 stages, 3 tabs"."""
    kinds = {(q["value"] or q["guess"])["choice"] for q in asked if q["topic"] == "kind"}
    what = {"checklist": "Checklist", "tasks": "Task list"}.get(next(iter(kinds)), "") if len(kinds) == 1 else ""
    return (what or f"FMS, {stages} {'stage' if stages == 1 else 'stages'}") + (f", {tabs} tabs" if tabs > 1 else "")


def last_question() -> dict:
    return {"key": key("", "", "other"), "tab": "", "stage": "", "topic": "other", "kind": TEXT, "guess": None, "why": "", "optional": True,
            "ask": "What else should BSM AI know about this system?"}


# ---- answers ----------------------------------------------------------------------------------------------

def _line(v, most: int) -> str:
    return _text(v)[:most]


def clean(kind: str, value: dict, cols: list[dict], choices: list[dict] | None = None) -> dict:
    """An answer as it is saved, with the headings of the columns it names, so that a moved column is noticed. ValueError
    says to a person what is wrong with it."""
    known = _by_col(cols)

    def column(c) -> int:
        if isinstance(c, bool) or not isinstance(c, int) or c not in known:
            raise ValueError("Pick a column of this tab")
        return c
    value = value if isinstance(value, dict) else {}
    if kind == CHOICE:
        if value.get("choice") not in [c["id"] for c in choices or []]:
            raise ValueError("Pick one of the answers")
        return {"choice": value["choice"]}
    if kind == PERSON:
        name, emp_id = _line(value.get("name"), MAX_NAME), _line(value.get("emp_id"), 30)
        if _a_role(name):
            raise ValueError("Give the person's own name, not a role such as HOD")
        return {"name": name, "emp_id": emp_id}
    if kind == COLUMN or kind == DOER and value.get("col") is not None:
        c = column(value.get("col"))
        return {"col": c, "heads": {str(c): known[c]["head"]}}
    if kind == DOER:
        if not (name := _line(value.get("name"), MAX_NAME)):
            raise ValueError("Give the doer's name, or the column that names the doer")
        return {"name": name}
    if kind == RULE:
        rules = value.get("rules")
        if not isinstance(rules, list) or len(rules) > MAX_RULES:
            raise ValueError(f"Give up to {MAX_RULES} conditions, or none")
        out, seen = [], set()
        for r in rules:
            r = r if isinstance(r, dict) else {}
            c, word, doer = column(r.get("col")), _line(r.get("is"), MAX_NAME), _line(r.get("doer"), MAX_NAME)
            if not word or not doer:
                raise ValueError("Each condition needs a column, what it says, and the doer")
            if (c, word.casefold()) in seen:
                raise ValueError(f"\"{word}\" is there twice: one condition can lead to one doer only")
            seen.add((c, word.casefold()))
            out.append({"col": c, "is": word, "doer": doer})
        return {"rules": out, "heads": {str(r["col"]): known[r["col"]]["head"] for r in out}}
    if not (text := _line(value.get("text"), MAX_TEXT)):
        raise ValueError("Write an answer")
    return {"text": text}


def say(kind: str, value: dict | None, cols: list[dict]) -> str:
    """An answer or a guess in words."""
    if value is None:
        return ""
    if kind == CHOICE:
        return next(c[value["choice"]] for c in CHOICES.values() if value["choice"] in c)
    if kind == PERSON:
        return f"{value['name']} (employee ID {value['emp_id']})" if value["emp_id"] else value["name"]
    if kind == RULE:
        return "; ".join(f"{r['doer']} when {_name(r['col'], cols)} is \"{r['is']}\"" for r in value["rules"]) or "No, always the same"
    if value.get("col") is not None:
        return _name(value["col"], cols) if kind == COLUMN else f"The name in column {_name(value['col'], cols)}"
    return value.get("name") or value.get("text") or ""


def _moved(value: dict, cols: list[dict]) -> dict | None:
    """The answer with its columns where their headings stand now; None when one can't be found for sure."""
    now, to = _by_col(cols), {}
    for c, head in (value.get("heads") or {}).items():
        if int(c) in now and now[int(c)]["head"] == head:
            to[int(c)] = int(c)
            continue
        found = [x["col"] for x in cols if head and x["head"] == head]
        if len(found) != 1:
            return None
        to[int(c)] = found[0]
    if all(a == b for a, b in to.items()):
        return value
    out = {**value, "heads": {str(to[int(c)]): head for c, head in value["heads"].items()}}
    if value.get("col") is not None:
        out["col"] = to[value["col"]]
    if value.get("rules"):
        out["rules"] = [{**r, "col": to[r["col"]]} for r in value["rules"]]
    return out


def apply(tab: str, layout: dict, cols: list[dict], answers: dict[str, dict]) -> tuple[dict, dict[str, dict | None]]:
    """The layout with people's answers in it, and the answers that changed on the way: a new value where a column moved, None
    where the answer no longer fits the sheet and has to be asked again."""
    stages, changed = [dict(s) for s in layout["stages"]], {}
    for i, s in enumerate(stages):
        keys = {t: key(tab, s["name"], t) for t in ("plan", "actual", "doer", "rule")}
        mine = {t: answers[k] for t, k in keys.items() if k in answers}
        for t, value in list(mine.items()):
            if (now := _moved(value, cols)) != value:
                changed[keys[t]] = now
                mine[t] = now
        mine = {t: v for t, v in mine.items() if v is not None}
        plan, actual = (mine[t]["col"] if t in mine else s[f"{t}_col"] for t in ("plan", "actual"))
        others = {x[k] for j, x in enumerate(stages) if j != i for k in ("plan_col", "actual_col")}
        if plan == actual or {plan, actual} & others:
            for t in ("plan", "actual"):
                if mine.pop(t, None) is not None:
                    changed[keys[t]] = None
        else:
            s.update(plan_col=plan, actual_col=actual)
        if "doer" in mine:
            col = mine["doer"].get("col")
            s.update(doer_col=col, doer=s["doer"] if col is not None else mine["doer"]["name"])
        if "rule" in mine:
            s["doer_rules"] = [{k: r[k] for k in ("col", "is", "doer")} for r in mine["rule"]["rules"]]
        if mine:
            s["answered"] = True
    people = {ds.normal_doer(v["of"]): v["name"] for v in answers.values() if "of" in v}
    if people != layout.get("people", {}):
        layout = {**layout, "people": people}
    if stages == layout["stages"]:
        return layout, changed
    heads, used = _by_col(cols), {}
    for s in stages:
        for c in (s["plan_col"], s["actual_col"], s["status_col"], *((s["doer_col"], *(r["col"] for r in s.get("doer_rules") or [])) if s.get("answered") else ())):
            if c is not None and (head := heads.get(c, {}).get("head")):
                used[f"{layout['header_row']}:{c}"] = head
    return {**layout, "stages": stages, "signature": used}, changed


def clash(tab: str, layout: dict, answers: dict[str, dict]) -> str:
    """Why these Plan and Actual columns can't all be right, "" when they can."""
    used: dict[int, str] = {}
    for s in layout["stages"]:
        for t in ("plan", "actual"):
            c = answers.get(key(tab, s["name"], t), {}).get("col", s[f"{t}_col"])
            if c in used:
                return f"Column {fl.column(c)} can't be used twice: it is a date of {used[c]}" + ("" if used[c] == s["name"] else f" and of {s['name']}")
            used[c] = s["name"]
    return ""


# ---- the skill ------------------------------------------------------------------------------------------------

def section(asked: list[dict]) -> str:
    """The answers for the system's skill; "" without any. `asked`: questions with "answer" (in words, "" for none)."""
    done = [q for q in asked if q["answer"]]
    if not done:
        return ""
    many = len({q["tab"] for q in asked if q["tab"]}) > 1
    lines = [SECTION, "", "People who know this system confirmed these. Where another line here says something else, these count."]
    groups: dict[tuple[str, str], list[str]] = {}
    for q in done:
        name = f"{NAMES['status']} \"{q['word']}\" leads to" if q["topic"] == "status" else f"{NAMES['person']} \"{q['word']}\" is" if q["topic"] == "person" else NAMES[q["topic"]]
        groups.setdefault((q["tab"], q["stage"]), []).append(f"- {name}: {q['answer']}")
    for (tab, stage), said in groups.items():
        title = f"### {stage or 'The whole system'}" + (f" (tab {tab})" if many and tab else "")
        lines += ["", title, "", *said]
    return "\n".join(lines)


def with_section(content: str, text: str) -> str:
    """A skill's text with this section in place of the one it had; the rest stays as it was written."""
    start = content.find(SECTION)
    if start >= 0:
        end = content.find("\n## ", start)
        content = content[:start].rstrip() + ("\n\n" + content[end:].lstrip() if end >= 0 else "")
    return f"{content.rstrip()}\n\n{text}" if text else content
