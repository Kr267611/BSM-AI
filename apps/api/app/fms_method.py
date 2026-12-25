"""How a system works, as its own sheet says it: What / Who / How / When of the system and of every stage, the statuses people
pick and where each one leads (Rules tab), where the Plan dates come from, and what the sheet lacks against the FMS playbook
(skills/fms.md). Pure: grids of cells in, plain data out; no database, no Google.

`read` works on a tab's grid as it is read for the score. `plans` and `notes` need other cells of the sheet
(departments.learn_methods). `page` puts them together with the numbers of now for the dashboard.
"""

import re
from collections import Counter

from . import fms_layout as fl
from .fms_layout import _cell, _text

NAMES = {**dict.fromkeys(fl.WHAT_ROW, "what"), **dict.fromkeys(fl.WHO_ROW, "who"), "how": "how",
         **dict.fromkeys(("when", "tat", "time", "target"), "when")}
PLAIN = ("what", "who", "how", "when")  # a row may carry one of these names inside a block instead of before the blocks
NOTES = re.compile(r"^\s*(rules?|how|how[ -]to[ -]use|instructions?)\s*$", re.I)  # tabs that explain the system
RULES_TAB = re.compile(r"^\s*rules?\s*$", re.I)
FINAL = re.compile(r"^\s*(final|current|over\s*all)\s*status\b", re.I)
CHECK = {"check", "check status"}  # what the sheet's formula says when the Rules tab has no line for a status
CLOSED = re.compile(r"\bclos|\bend\b|\bfinish|\bcomplete", re.I)
STEP_NO = re.compile(r"^(?:step|stage|st|s)\s*[-.]?\s*0*(\d+)\b\s*[-–:]?\s*", re.I)
OWN_NO = re.compile(r"^s\d+[\s_-]+", re.I)  # "S2_ACTION"
LINK = re.compile(r"^https?://", re.I)
CLOCK = re.compile(r"^(\d{1,2}):(\d{2})(?::\d{2})?\s*([ap]m)?$", re.I)
FREQ = re.compile(r"^freq", re.I)
OFTEN = {"2m": "Every 2 months", "d": "Daily", "w": "Weekly", "f": "Fortnightly", "m": "Monthly", "q": "Quarterly", "h": "Half-yearly", "hy": "Half-yearly",
         "y": "Yearly", "a": "Yearly"}
BEFORE = re.compile(r"^S\d+ (Plan|Actual)$")  # a Plan date counted from another stage's date
FEW_WORDS = 12     # more different texts than this in a Status column are remarks, not statuses to pick from
FINAL_WORDS = 8    # the most common texts of the Final Status column
MAX_TASKS = 300    # tasks of a checklist
MAX_TEXT = 300     # letters of one text from the sheet
MAX_LINES = 60     # lines of a tab in plain words
MAX_DAYS = 365     # a larger number above the headings is a date, not a number of days
FROM = 4           # columns named as the source of a Plan date

# ---- one tab: what its cells say ---------------------------------------------------------------------


def _cut(text: str) -> str:
    return text if len(text) <= MAX_TEXT else text[:MAX_TEXT - 3] + "…"


def _said(v) -> str:
    """A cell's text; "" for a dash, a link or a helper number of the sheet's formulas."""
    text = _text(v)
    return "" if text.lower() in fl.NO_VALUE or LINK.match(text) or fl.HELPER.match(text) else _cut(text)


def _number(v) -> float | None:
    try:
        return float(v) if not isinstance(v, bool) and _text(v) else None
    except ValueError:
        return None


def time_given(v) -> tuple[str, int | None]:
    """The time a stage gets, in words, and as a number of whole days when it is one. Part of a day is a duration under six
    hours ("1 hour"), else a time of day ("by 11:15")."""
    n = _number(v)
    if n is None:
        text = _said(v) if "://" not in _text(v) else ""
        if not (m := CLOCK.match(text)):
            return text, None
        n = (int(m[1]) % (12 if m[3] else 24) + (12 if (m[3] or "").lower() == "pm" else 0)) / 24 + int(m[2]) / 1440
    if not 0 < n <= MAX_DAYS:
        return "", None
    if n >= 1:
        whole = n == int(n)
        return f"{int(n) if whole else round(n, 1)} {'day' if n == 1 else 'days'}", int(n) if whole else None
    hours, minutes = divmod(round(n * 1440), 60)
    if n >= 0.25:
        return f"by {hours}:{minutes:02}", None
    return " ".join(f"{k} {one if k == 1 else one + 's'}" for k, one in ((hours, "hour"), (minutes, "minute")) if k), None


def _blocks(values: list[list], layout: dict) -> list[range]:
    """The columns of every stage: from its Plan to the next heading that says Plan."""
    header = [_text(v) for v in values[layout["header_row"] - 1]]
    plans = [s["plan_col"] for s in layout["stages"]]
    starts = sorted({*plans, *(c for c, v in enumerate(header) if c > plans[0] and fl.PLAN_IN.search(v) and c not in
                               {s[k] for s in layout["stages"] for k in ("actual_col", "status_col")})})
    return [range(p, next((c for c in starts if c > p), len(header))) for p in plans]


def _named_rows(values: list[list], layout: dict) -> dict[str, int]:
    """Which row above the headings is What, Who, How and When. A row of numbers without a name is When."""
    h, first, out, loose = layout["header_row"] - 1, layout["stages"][0]["plan_col"], {}, None
    blocks = _blocks(values, layout)
    for r in range(h):
        cells = [" ".join(re.sub(r"[^a-z ]", " ", _text(v).lower()).split()) for v in values[r]]
        name = next((NAMES[c] for c in cells[:first] if c in NAMES), None) or next((c for c in cells if c in PLAIN), None)
        if name:
            if name not in out or name in cells:  # a row called "What" is it, whatever a "Step" row before it said
                out[name] = r
        elif 2 * sum(1 for b in blocks if (n := _number(_in_block(values, r, b))) and 0 < n <= MAX_DAYS) >= len(blocks):
            loose = r
    if "when" not in out and loose is not None:
        out["when"] = loose
    return out


def _in_block(values: list[list], r: int | None, cols: range):
    """The first cell of a row that says something in these columns, without the row's own name."""
    if r is None:
        return ""
    return next((v for c in cols if _said(v := _cell(values, r, c)) and _text(v).lower() not in PLAIN), "")


def _numbers(names: list[str]) -> list[int]:
    """The stages' own numbers ("STEP 2 - ..." is 2), or their places when those are missing or used twice."""
    own = [int(m[1]) if (m := STEP_NO.match(n)) else i for i, n in enumerate(names, 1)]
    return own if len(set(own)) == len(own) else list(range(1, len(names) + 1))


def _count(values: list[list], first: int, col: int) -> tuple[list[dict], int]:
    """The texts of a column, the most common first, and how many different ones; "done " is "Done"."""
    n: Counter = Counter()
    typed: dict[str, Counter] = {}
    for r in range(first, len(values)):
        if text := _text(_cell(values, r, col)):
            n[text.casefold()] += 1
            typed.setdefault(text.casefold(), Counter())[text] += 1
    return [{"text": _cut(typed[k].most_common(1)[0][0]), "n": c} for k, c in n.most_common()], len(n)


def is_checklist(layout: dict) -> bool:
    return len(layout["stages"]) == 1 and layout["stages"][0]["name"] == "Checklist"


def _tasks(values: list[list], layout: dict, header: list[str]) -> dict:
    """A checklist's tasks, once each: a task has one row per day it is due."""
    def col(pattern):
        return next((c for c, v in enumerate(header) if pattern.match(v)), None)
    task, often, who = col(fl.TASK), col(FREQ), layout["stages"][0]["doer_col"]
    rows: dict[tuple, dict] = {}
    for r in range(layout["data_row"] - 1, len(values)):
        what, name, freq = (_text(_cell(values, r, c)) if c is not None else "" for c in (task, who, often))
        if what:
            rows.setdefault((what.casefold(), name.casefold()), {"task": _cut(what), "who": name, "often": OFTEN.get(freq.lower(), freq)})
    return {"total": len(rows), "rows": list(rows.values())[:MAX_TASKS]}


def read(values: list[list], layout: dict) -> dict:
    """One tab's own words about its work. "texts": how many different texts a column holds; with too many its words are left out."""
    h, data, stages = layout["header_row"] - 1, layout["data_row"] - 1, layout["stages"]
    header = [_text(v) for v in values[h]] if h < len(values) else []
    named, first = _named_rows(values, layout), stages[0]["plan_col"]

    def heading(c: int | None) -> str:
        return header[c] if c is not None and c < len(header) else ""

    def words_in(name: str, cols: range) -> str:
        v = _in_block(values, named.get(name), cols)
        return _said(v) if _number(v) is None else ""
    lines = {k: words_in(k, range(1, first)) for k in PLAIN}
    lines["when"] = time_given(_in_block(values, named.get("when"), range(1, first)))[0]

    out = []
    for s, no, block in zip(stages, _numbers([s["name"] for s in stages]), _blocks(values, layout)):
        what, who, how = (words_in(k, block) for k in ("what", "who", "how"))
        when, days = time_given(_in_block(values, named.get("when"), block))
        status = s["status_col"] if s["status_col"] is not None and not re.search("remark", heading(s["status_col"]), re.I) else None
        words, texts = _count(values, data, status) if status is not None else ([], 0)
        out.append({"no": no, "name": s["name"], "what": what if what and not STEP_NO.fullmatch(what) else STEP_NO.sub("", s["name"]) or s["name"],
                    "who": s["doer"] if s.get("answered") and s["doer"] else who or s["doer"], "who_column": heading(s["doer_col"]), "how": how, "when": when, "tat": days,
                    "fill": {"plan": fl.column(s["plan_col"]), "actual": fl.column(s["actual_col"]), "status": fl.column(status) if status is not None else ""},
                    "words": words if texts <= FEW_WORDS else [], "texts": texts})

    finals = [(_count(values, data, c), c) for c, v in enumerate(header) if FINAL.match(v)]
    (words, texts), col = max(finals, key=lambda f: (f[0][1], sum(w["n"] for w in f[0][0]))) if finals else (([], 0), None)
    last = next((r for r in range(len(values) - 1, data - 1, -1) if any(_text(v) for v in values[r])), data)
    return {"lines": lines, "row": [heading(c) for c in layout["key_cols"] if heading(c)], "stages": out,
            "final": {"name": header[col], "words": words[:FINAL_WORDS], "texts": texts} if col is not None else None,
            "check": sum(w["n"] for w in words if w["text"].casefold() in CHECK), "last_row": last + 1,
            "tasks": _tasks(values, layout, header) if is_checklist(layout) else None}


def notes(values: list[list]) -> list[str]:
    """The lines of a tab that explains something in plain words; numbers and dates alone are left out."""
    out = []
    for row in values:
        cells = [t for v in row if (t := _text(v)) and re.search(r"[^\W\d_]{2}", t)]
        if cells:
            out.append(_cut(" · ".join(cells)))
    return out[:MAX_LINES]


# ---- where the Plan dates come from --------------------------------------------------------------------

_OTHER_TAB = re.compile(r"(?:'((?:[^']|'')+)'|([^\W\d][\w.]*))!\$?[A-Z]{1,3}\$?\d*(?::\$?[A-Z]{1,3}\$?\d*)?")
_REF = re.compile(r"(?<![\w.$])\$?([A-Z]{1,3})\$?(\d+)(?::\$?[A-Z]{1,3}\$?\d*)?(?![\w(])")
_PLUS = re.compile(r"\+\s*(\d{1,3})\s*(?=[,)}]|$)")
_WORKDAY = re.compile(r"WORKDAY(?:\.INTL)?\((?:[^(),]|\([^()]*\))*,\s*(\d{1,3})\s*[,)]", re.I)
_OFF = {"Sundays": re.compile(r"WORKDAY\.INTL\(.*?,\s*(?:11|\"0000001\")\s*[,)]", re.I | re.S), "Saturdays and Sundays": re.compile(r"WORKDAY\(", re.I)}


def _index(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def plans(formulas: list[list], values: list[list], layout: dict) -> list[dict | None]:
    """Per stage, where its Plan date comes from. `formulas`: the heading row and some data rows, with their formulas.
    None: no Plan stands in those rows, so nothing is known."""
    header = [_text(v) for v in values[layout["header_row"] - 1]]
    when, blocks = _named_rows(values, layout).get("when"), _blocks(values, layout)
    roles = {}
    for s, no in zip(layout["stages"], _numbers([s["name"] for s in layout["stages"]])):
        block = blocks[layout["stages"].index(s)]
        roles.update({c: f"S{no} {OWN_NO.sub('', header[c])}" for c in block if c < len(header) and header[c]})
        roles.update({c: f"S{no} {name}" for c, name in ((s["status_col"], "Status"), (s["actual_col"], "Actual"), (s["plan_col"], "Plan")) if c is not None})

    def one(s: dict, block: range) -> dict | None:
        cells = [_cell(formulas, r, s["plan_col"]) for r in range(len(formulas))]
        formula = next((c for c in cells if isinstance(c, str) and c.lstrip().startswith("=")), None)
        if formula is None:
            return {"typed": True, "from": [], "days": None, "off": ""} if any(_text(c) for c in cells[1:]) else None
        off = next((name for name, pattern in _OFF.items() if pattern.search(formula)), "")
        text = re.sub(r'"[^"]*"', '""', formula)
        found = [(m.start(), f"tab {(m[1] or m[2]).replace(chr(39) * 2, chr(39))}") for m in _OTHER_TAB.finditer(text)]
        text = _OTHER_TAB.sub(lambda m: " " * len(m[0]), text)
        days = {int(m[1]) for p in (_PLUS, _WORKDAY) for m in p.finditer(text)}
        for m in _REF.finditer(text):
            c, r = _index(m[1]), int(m[2])
            if r <= layout["header_row"]:
                if r - 1 == when or when is None and c in block:
                    n = _number(_cell(values, r - 1, c))
                    days |= {int(n)} if n and n == int(n) and n <= MAX_DAYS else set()
            elif c != s["plan_col"] and (name := roles.get(c) or (header[c] if c < len(header) else "")):
                found.append((m.start(), name))
        return {"typed": False, "from": list(dict.fromkeys(name for _, name in sorted(found)))[:FROM], "days": days.pop() if len(days) == 1 else None, "off": off}
    return [one(s, b) for s, b in zip(layout["stages"], blocks)]


# ---- all of it for the screen -----------------------------------------------------------------------------

def _leads(text: str) -> dict:
    """Where a rule leads: "2", "S2" and "Stage 2" are stage 2."""
    m = STEP_NO.match(text) or re.match(r"^(\d+)$", text)
    closed = bool(CLOSED.search(text))
    return {"next": "" if closed else m[1] if m else text, "closed": closed}


def _with_rules(stage: dict, rules: list[dict]) -> list[dict]:
    """The stage's statuses with where each leads: those in use first, then those only the Rules tab has. "next" None: no rule."""
    if not rules:
        return stage["words"]

    def about(r: dict) -> bool:
        m = STEP_NO.match(r["stage"]) or re.match(r"^(\d+)$", r["stage"])
        return int(m[1]) == stage["no"] if m else r["stage"].casefold() in (stage["name"].casefold(), stage["what"].casefold())
    own = {r["status"].casefold(): r for r in rules if about(r)}
    used = {w["text"].casefold() for w in stage["words"]}
    return [{**w, **(_leads(own[k]["next"]) if (k := w["text"].casefold()) in own else {"next": None, "closed": False})} for w in stage["words"]] \
        + [{"text": r["status"], "n": 0, **_leads(r["next"])} for k, r in own.items() if k not in used]


def unruled(stage: dict, rules: list[dict]) -> list[str]:
    """The statuses in use at a stage that the Rules tab has no line for; [] for a sheet without rules."""
    return [w["text"] for w in _with_rules(stage, rules) if w["next"] is None and not w["closed"]] if rules else []


def _join(items: list) -> str:
    items = [str(x) for x in items]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _where(found: list[tuple[dict, dict]], many: bool) -> str:
    """"stage 2", "stages 1 and 3"; with several tabs also the tab."""
    tabs: dict[str, list] = {}
    for part, stage in found:
        tabs.setdefault(part["tab"], []).append(stage["no"])
    return ", ".join(f"{'stage' if len(n) == 1 else 'stages'} {_join(n)}" + (f" of {tab}" if many else "") for tab, n in tabs.items())


def _counted(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def _checks(parts: list[dict], extra: dict | None, health: dict) -> list[dict]:
    """The playbook's points, each with what the sheet lacks. ok None: the sheet was not looked at for it yet."""
    def point(key: str, text: str, why: list[str], ok: bool | None = None) -> dict:
        why = [w for w in why if w]
        return {"key": key, "text": text, "ok": not why if ok is None and why != ["?"] else ok, "why": "" if why == ["?"] else " ".join(why)}
    check, word = (n, "CHECK STATUS") if (n := health.get("check_status", 0)) else (sum(p["check"] for p in parts), "Check")
    clean = point("clean", "No rows that need cleaning", [
        f"{_counted(check, 'cell says', 'cells say')} {word}: the status they have is not in the Rules tab." if check else "",
        f"{_counted(n, 'row is', 'rows are')} marked as a duplicate." if (n := health.get("duplicate", 0)) else "",
        f"{_counted(n, 'date', 'dates')} can't be read." if (n := health.get("unparsed", 0)) else ""])
    work = [p for p in parts if not p["tasks"]]
    if not work:
        tasks = [t for p in parts for t in p["tasks"]["rows"]]

        def without(key: str, one: str, many: str) -> str:
            n = sum(1 for t in tasks if not t[key])
            return f"{n} of {_counted(len(tasks), 'task', 'tasks')} {one if n == 1 else many}." if n else ""
        return [point("doer", "Every task has a doer", [without("who", "has no name", "have no name")]),
                point("often", "Every task says how often", [without("often", "does not say how often", "do not say how often")]), clean]

    many = len(work) > 1
    stages = [(p, s) for p in work for s in p["stages"]]

    def those(test) -> str:
        found = [(p, s) for p, s in stages if test(s)]
        return _where(found, many) if found else ""
    top = [k.capitalize() for k in PLAIN[:3] if not any(p["lines"][k] for p in work)]
    known = [s["plan"] for _, s in stages if s["plan"]]
    text = any(RULES_TAB.match(n["tab"]) and n["lines"] for n in (extra or {}).get("notes", []))
    no_final = [p["tab"] for p in work if not p["final"]]
    return [
        point("top", "What, Who and How stand at the top", [f"Not filled in: {', '.join(top)}." if top else ""]),
        point("doer", "Every stage has a doer", [f"No doer for {w}." if (w := those(lambda s: not (s["who"] or s["who_column"]))) else ""]),
        point("time", "Every stage says how much time it gets", [
            f"No time for {w}." if (w := those(lambda s: not s["when"])) else "",
            *(f"S{_where([(p, s)], many)[1:]}: the When row says {s['when']}, the Plan formula adds {s['plan']['days']}."
              for p, s in stages if s["plan"] and s["plan"]["days"] and s["tat"] and s["plan"]["days"] != s["tat"]
              and (s is p["stages"][0] or any(BEFORE.match(f) for f in s["plan"]["from"])))]),
        point("plan", "Plan dates come from a formula", [f"Typed by hand in {w}." if (w := those(lambda s: s["plan"] and s["plan"]["typed"])) else ""] if known else ["?"]),
        point("status", "Every stage has a Status with fixed words", [
            f"No Status column in {w}." if (w := those(lambda s: not s["fill"]["status"])) else "",
            f"Free text instead of fixed words in {w}." if (w := those(lambda s: s["texts"] > FEW_WORDS)) else ""]),
        point("rules", "A Rules tab says where each status leads", ["?"] if extra is None else [
            "" if extra["rules"] else "Its Rules tab is plain text, so no formula can use it." if text else "There is no Rules tab."]),
        point("final", "Final Status says where each item stands", [
            f"There is no Final Status column{f' in {_join(no_final)}' if many else ''}." if no_final else ""]),
        clean]


def page(parts: list[dict], extra: dict | None, now: dict, health: dict) -> dict:
    """Everything about how a system works. `parts`: `read` of every counted tab with its name; `extra`: {"rules", "notes", "plans"} of
    departments.learn_methods, None before that; `now`: {"stages": {(tab, stage): numbers}, "items": {tab: numbers}}."""
    out = []
    for p in parts:
        come = ((extra or {}).get("plans") or {}).get(p["tab"]) or []
        stages = [] if p["tasks"] else [
            {**s, "words": _with_rules(s, (extra or {}).get("rules") or []), "plan": come[i] if i < len(come) else None,
             **(now.get("stages", {}).get((p["tab"], s["name"])) or {"open": 0, "late": 0, "longest": 0, "doers": [], "more_doers": 0})} for i, s in enumerate(p["stages"])]
        out.append({**p, "stages": stages, "items": None if p["tasks"] else now.get("items", {}).get(p["tab"]) or {"all": 0, "running": 0}})
    return {"parts": out, "notes": (extra or {}).get("notes") or [], "checks": _checks(out, extra, health)}
