"""Which tabs of a sheet hold one system's work. Pure: no database, no Google.

A system's work may be spread over several tabs (shortlisting in one, joining in the next): they count together. A tab with
the same jobs once more, last year's list or the company's own score tab must not. What can't be told from the cells is
asked, never guessed (docs/superpowers/specs/2026-12-24-fms-many-tabs-design.md).
"""

import re
from collections import Counter
from datetime import date

from . import fms_layout
from .fms_feeder import SCORE_TAB

COPY = re.compile(r"\b(?:copy|old|archive|blank|sample|test|bkp|backup\d*)\b|\bback[-\s.]*\d", re.I)  # also "Back-14.04.24"
UNNAMED = re.compile(r"^Stage \d+$")  # what fms_layout calls a stage that has no name in the sheet
SERIAL = {"sr", "srno", "sn", "sno", "sl", "slno", "serial", "serialno", "serialnumber", "no"}  # headings of a serial number
MAX_READ = 8     # tabs with stages that are read in full
NOT_READ = "not read: this sheet has many tabs with stages"
RARE = 3         # a word in at most this many rows of a tab tells its rows apart
MARKS = 6        # such words kept per row
SAME, SOME = 0.9, 0.2  # shares of jobs that are also in a counted tab: "the same tab once more", "some of it"
STAGE = 0.5      # a stage with this share of its jobs in the other tab is the same stage, whatever it is called there


def by_name(tab: str) -> str:
    """Why a tab is left out by its name alone, "" for a tab to look into."""
    if SCORE_TAB.match(tab):
        return "the company's own score tab"
    return "a copy or an old tab, by its name" if COPY.search(tab) else ""


def _marks(values: list[list], layout: dict) -> dict[int, tuple[str, ...]]:
    """Per sheet row, what tells it apart: the words and numbers left of the stages that few rows share. Serial numbers and
    dates say nothing, because every tab has the same ones."""
    head = values[layout["header_row"] - 1]
    cols = [c for c in range(min(s["plan_col"] for s in layout["stages"]))
            if re.sub(r"[^a-z]", "", str(head[c] if c < len(head) else "").lower()) not in SERIAL]
    rows = {}
    for i, r in enumerate(values[layout["data_row"] - 1:], layout["data_row"]):
        cells = [r[c] for c in cols if c < len(r)]
        rows[i] = {t: None for v in cells if len(t := " ".join(str("" if v is None else v).split()).casefold()) > 1
                   and (fms_layout.parse_date(v) is None or isinstance(v, float) and v % 1)}  # a date with a time is rare
    seen = Counter(t for r in rows.values() for t in r)
    return {i: tuple(t for t in r if seen[t] <= RARE)[:MARKS] for i, r in rows.items()}


def part(tab: str, values: list[list], system: str) -> dict:
    """One tab read in full: its stages, its jobs, and what tells its rows apart. ValueError when it has no stages."""
    layout = fms_layout.detect(values, title=tab)
    jobs, unparsed = fms_layout.extract(values, layout, system)
    return {"tab": tab, "layout": layout, "jobs": jobs, "unparsed": unparsed, "unread": fms_layout.unread(values, layout),
            "rows": len(values), "header": [str(c) for c in values[layout["header_row"] - 1]], "marks": _marks(values, layout)}


def _looks(p: dict, job) -> list[int]:
    """What this job would look like in another tab: the same row word and Plan date, with its stage or its Actual date."""
    return [hash((m, job.plan, x)) for m in p["marks"].get(job.row_no, ()) for x in (job.stage.casefold(), job.actual)]


def _also_in(p: dict, others: list[dict]) -> tuple[int, int, bool]:
    """How many of p's jobs are also in the others, how many could be compared, and whether that is a good part of them
    or of one stage. A few are chance: two steps of one person planned and done on the same days."""
    there = {k for o in others for j in o["jobs"] for k in _looks(o, j)}
    looks = [(j.stage, x) for j in p["jobs"] if (x := _looks(p, j))]
    every, same = Counter(s for s, _ in looks), Counter(s for s, x in looks if not there.isdisjoint(x))
    twice = same.total()
    return twice, len(looks), twice > 0 and (twice >= SOME * len(looks) or any(n > 2 and n >= STAGE * every[s] for s, n in same.items()))


def _stage_names(layout: dict) -> list[str]:
    return [s["name"].casefold() for s in layout.get("stages", [])]


def _verdict(p: dict, picked: list[dict]) -> tuple[bool, str, str]:
    """(count it, the note beside it, what to ask a person) for one more tab, with the tabs counted so far."""
    tab, jobs = p["tab"], p["jobs"]
    if why := by_name(tab):
        return False, f"{why}: not counted", ""
    if jobs is None:
        return False, NOT_READ, ""
    twin = next((q["tab"] for q in picked if sorted(_stage_names(q["layout"])) == sorted(_stage_names(p["layout"]))), "")
    if not jobs and len(p["layout"]["stages"]) > 1 and all(UNNAMED.match(s["name"]) for s in p["layout"]["stages"]):
        return False, "no job with a date, and its stages have no names", ""
    if not jobs:
        return (False, f"no job with a date, and the same stages as {twin}", "") if twin else (True, "no job with a date yet", "")
    twice, compared, part_of_it = _also_in(p, picked)
    where = ", ".join(q["tab"] for q in picked if q["jobs"] and _also_in(p, [q])[0]) if twice else ""
    if compared * 2 < len(jobs):
        every = ", ".join(q["tab"] for q in picked)
        return (False, "its rows have no name or number to compare them by",
                f"BSM AI can't tell whether the jobs in the tab {tab} are also in {every}")
    if twice >= SAME * compared:
        return False, f"the same jobs as in {where}", ""
    if part_of_it or any(_also_in(q, [p])[2] for q in picked if q["jobs"]):
        return (False, f"{twice} of its jobs are also in {where}: they would count twice",
                f"{twice} of the {len(jobs)} jobs in the tab {tab} are also in {where}")
    if twin:
        return (False, f"the same stages as {twin}, but other jobs: tick it if it is part of this work, and not an older list",
                f"the tab {tab} has the same stages as {twin}, but other jobs")
    return True, "", ""


def _by_company(p: dict, company: dict[str, list[tuple[int, int]]]) -> tuple[bool, str, str]:
    """_verdict for a sheet whose own score formulas say which tabs count (fms_feeder.company)."""
    tab = p["tab"]
    if tab not in company:
        why = by_name(tab)
        return False, f"{why}: not counted" if why else "the company's own score does not count it", ""
    stages = p["layout"]["stages"]
    # A pair that begins or ends in a stage's own columns is a slip in the formula ("Actual, Status"): the headings are right.
    ours = {c for s in stages for c in (s["plan_col"], s["actual_col"])}
    unknown = [f"{fms_layout.column(a)}:{fms_layout.column(b)}" for a, b in company[tab] if not ours & {a, b}]
    return True, "counted in the company's own score", \
        (f"the company's own score counts a stage in columns {', '.join(unknown)} of the tab {tab}, which BSM AI does not find"
         if unknown else "")


def judge(parts: list[dict], company: dict[str, list[tuple[int, int]]] | None = None) -> list[dict]:
    """The same parts, best tab first, each with "pick" (count it), "note" (why), "ask" (what a person must decide), and
    the days its first and last job are planned for. `company`: the tabs that the company's own score counts, when its
    formulas say so: then those count and no others."""
    picked: list[dict] = []
    company = company or {}
    said = any(p["tab"] in company for p in parts)
    for i, p in enumerate(parts):
        if said:
            pick, note, ask = _by_company(p, company)
        elif i:
            pick, note, ask = _verdict(p, picked)
        else:
            alone = bool(SCORE_TAB.match(p["tab"]))
            pick, note = True, "the company's own score tab" if alone else ""
            ask = f"the only tab with stages is {p['tab']}, the company's own score tab" if alone else ""
        days: list[date] = [j.plan for j in p["jobs"] or []]
        p.update(pick=pick, note=note, ask=ask, **{"from": min(days).isoformat() if days else None,
                                                   "to": max(days).isoformat() if days else None})
        if pick:
            picked.append(p)
    if lost := [t for t in company if all(p["tab"] != t for p in parts)]:
        why = f"the company's own score counts the tab {', '.join(lost)}, but BSM AI finds no stages in it"
        picked[0]["ask"] = "; ".join(x for x in (picked[0]["ask"], why) if x)
    for p in parts:
        p.pop("marks", None)  # as big as the tab, and not needed any more
    return parts


def layout_of(parts: list[dict]) -> dict:
    """Several tabs as one saved layout: the first tab's, with the others in "more"."""
    first, *rest = parts
    own = {k: v for k, v in first["layout"].items() if k != "more"}
    return {**own, "more": [{"tab": p["tab"], "layout": p["layout"]} for p in rest]} if rest else own


def tabs_of(tab: str, layout: dict) -> list[str]:
    """The tabs a saved layout counts."""
    return [tab, *(m["tab"] for m in layout.get("more", []))]


def together(tab: str, layout: dict) -> list[tuple[str, dict]]:
    """The counted tabs of a saved layout, each with its own layout. A stage name that two tabs use for different work gets
    its tab's name; tabs with the same stages are one process in several lists, so their stages count together."""
    out = [(tab, {k: v for k, v in layout.items() if k != "more"}), *((m["tab"], m["layout"]) for m in layout.get("more", []))]
    names = {t: _stage_names(x) for t, x in out}

    def clash(t: str, name: str) -> bool:
        return any(name.casefold() in other and other != names[t] for other in names.values())
    return [(t, {**x, "stages": [{**s, "name": f"{s['name']} ({t})"} if clash(t, s["name"]) else s for s in x.get("stages", [])]})
            for t, x in out] if len(out) > 1 else out
