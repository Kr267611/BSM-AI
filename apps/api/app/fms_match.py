"""Does the sheet's own score count what BSM AI counts? Pure: no database, no Google.

A sheet's score tab ("Data Feeder", fms_feeder) is made from one template: the days in the first row, a heading "Current Week
Planned" (F3), and below it the counts. F4 planned, G4 done, H4 the score; then either F5 done and G5 on time, or F5 on time and
G5 late. Further down F:G hold the Plan and Actual copied from the work tabs and J:K the same as whole days; the counts use J:K.
`read` takes such a tab, `compare` counts BSM AI's jobs of the same days and says in plain words where the two part.
"""

from datetime import date, timedelta

from . import dept_score as ds, fms_feeder, fms_layout

NAMED = 5  # stages named in one reason
LONG = 50  # letters of a stage's name in a reason
UNKNOWN = "BSM AI did not find out why. Compare the jobs of these days by hand."
NOT_ALL = "That does not explain all of it."
Count = tuple[int, int, int]  # planned, done, on time


def month_to_date(today: date) -> tuple[date, date]:
    """The days the company scores: the 1st of the month to yesterday; on the 1st, the whole month before."""
    last = today - timedelta(days=1)
    return last.replace(day=1), last


def _at(values: list[list], r: int, c: int):
    return values[r][c] if r < len(values) and c < len(values[r]) else ""


def _number(v) -> float | None:
    if isinstance(v, str):
        try:
            return float(v.replace(",", "").rstrip("% "))
        except ValueError:
            return None
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _days(rows: list[list]) -> tuple[date | None, date | None]:
    """The first date above the headings that has something beside it, and that. A lone date before them is today's."""
    for r in rows:
        for a, b in zip(r, r[1:]):
            if (x := fms_layout.parse_date(a)) and b not in ("", None):
                return x, fms_layout.parse_date(b)
    return None, None


def _count(jobs: list[tuple[date, date | None]], until: date | None) -> Count:
    """`until`: a job done after this day is not done yet."""
    done = [(p, a) for p, a in jobs if a and (not until or a <= until)]
    return len(jobs), len(done), sum(a <= p for p, a in done)


def read(values: list[list]) -> dict | None:
    """The days, counts and jobs of a score tab; None when it does not have the headings. start None: its days are wrong.
    planned None: its counts can't be read."""
    at = next(((r, c) for r, row in enumerate(values[:fms_feeder.SCAN_ROWS]) for c, v in enumerate(row)
               if isinstance(v, str) and fms_feeder.SCORE_HEAD.match(v)), None)
    if not at:
        return None
    r, c = at
    start, end = _days(values[:r])
    own = {"start": start, "end": end, "at": at, "planned": None, "done": None, "on_time": None, "jobs": [], "missed": [], "odd": 0, "until": end, "score": None}
    if not start or not end or start > end:
        return {**own, "start": None, "end": None}
    jobs, missed, odd = [], [], 0
    for i in range(r + 3, len(values)):
        copy, day = (fms_layout.parse_date(_at(values, i, k)) for k in (c, c + 4))
        if day and start <= day <= end:
            jobs.append((day, actual := fms_layout.parse_date(raw := _at(values, i, c + 5))))
            odd += actual is None and isinstance(raw, (int, float))
        elif not day and copy and start <= copy <= end:
            missed.append((copy, fms_layout.parse_date(_at(values, i, c + 1))))
    f4, g4, f5, g5 = (_number(_at(values, r + i, c + k)) for i in (1, 2) for k in (0, 1))
    if None in (f4, g4, f5, g5):
        return own
    split = f5 != g4 or (g5 == 0 and f5 == _count(jobs, end)[2])  # on time above late; else F5 says G4 once more
    return {**own, "planned": int(f4), "done": int(g4), "on_time": int(f5 if split else g5), "jobs": jobs, "missed": missed, "odd": odd, "split": split,
            "until": None if split else end, "score": _number(_at(values, r + 1, c + 2))}


def best(tabs: dict[str, list[list]]) -> str:
    """Of several score tabs the one in use: the first ("Data Feeder" before "Data Feeder1") with days and counts, else the first."""
    own = {t: o for t in sorted(tabs, key=lambda t: (len(t.strip()), t)) if (o := read(tabs[t]))}
    return next((t for t, o in own.items() if o["start"] and o["planned"] is not None), next(iter(own), ""))


def _side(c: Count) -> dict:
    return {"planned": c[0], "done": c[1], "on_time": c[2], "score_pct": ds.company_score(*c)}


def _n(n: int) -> str:
    return f"{n} {'job' if n == 1 else 'jobs'}"


def _short(name: str) -> str:
    return name if len(name) <= LONG else name[:LONG].rstrip() + "…"


def _listed(names: list[str]) -> str:
    return ", ".join(names[:NAMED]) + (f" and {len(names) - NAMED} more" if len(names) > NAMED else "")


def _columns(own: dict, jobs: list, company: dict, stages: list) -> tuple[list[str], list[tuple], bool]:
    """What the score's formula takes against BSM AI's stages: the reasons, the jobs of the stages it leaves out, and whether it
    takes something BSM AI does not have, so that nobody can say how many jobs that is."""
    if not company:
        return [], [], False
    several = len({t for t, *_ in stages}) > 1
    letters = lambda p: " and ".join(fms_layout.column(x) for x in p)  # noqa: E731
    known = {(t, (p, a)) for t, _, p, a in stages}
    extra = [(t, pair) for t, pairs in company.items() for pair in pairs if (t, pair) not in known]
    reasons, left, names = [], [], []
    for tab, stage, plan, actual in stages:
        if (plan, actual) in company.get(tab, []):
            continue
        if near := next((x for x in extra if x[0] == tab and abs(x[1][0] - plan) <= 1), None):
            extra.remove(near)
            reasons.append(f"For the stage {_short(stage)} it takes the columns {letters(near[1])}, BSM AI takes {letters((plan, actual))}.")
        elif mine := [(p, a) for t, s, p, a in jobs if (t, s) == (tab, stage)]:
            left += mine
            names.append(_short(stage) + (f" of the tab {tab}" if several else ""))
    unsure = bool(reasons)
    if names:
        what = f"the stage {names[0]}" if len(names) == 1 else f"{len(names)} stages: {_listed(names)}"
        reasons.append(f"Its formula leaves out {what} ({_n(len(left))}).")
    tabs = {t for t, *_ in stages}
    for tab in dict.fromkeys(t for t, _ in extra):
        cols = [letters(pair) for t, pair in extra if t == tab]
        reasons.append(f"It also counts the tab {tab}, which BSM AI does not." if tab not in tabs else
                       f"It also counts the columns {_listed(cols)} of the tab {tab}, where BSM AI has no stage.")
    return reasons, left, unsure or bool(extra)


def _cells(own: dict, rows: Count) -> list[str]:
    """Count cells that do not say what the tab's own rows say."""
    r, c = own["at"]
    name = lambda i, k: f"{fms_layout.column(c + k)}{r + 1 + i}"  # noqa: E731
    out = []
    if (odd := own["done"] - rows[1]) and odd == own["odd"] and 0 <= own["on_time"] - rows[2] <= odd:
        out.append(f"It takes {_n(odd)} as done whose Actual is not a date.")
        rows = (rows[0], own["done"], own["on_time"])
    for i, (key, word, cell) in enumerate((("planned", "planned", name(1, 0)), ("done", "done", name(1, 1)),
                                           ("on_time", "on time", name(2, 0 if own["split"] else 1)))):
        if own[key] == rows[i]:
            continue
        late = rows[1] - rows[2]
        out.append(f"Its cell for on time ({cell}) counts the late jobs: {late} instead of {rows[2]}." if key == "on_time" and own[key] == late
                   else f"Its cell for {word} ({cell}) says {own[key]}, but its own rows have {rows[i]}.")
    if own["score"] is not None and own["planned"]:
        right = (round((own["done"] / own["planned"] - 1) * 100, 2) + 0.0, ds.company_score(own["planned"], own["done"], own["on_time"]))
        if all(abs(own["score"] - x) > 0.1 for x in right):
            out.append(f"Its score cell ({name(1, 2)}) says {own['score']:.2f}, but its own counts give {right[1 if own['split'] else 0]:.2f}.")
    return out


def compare(own: dict, jobs: list[tuple[str, str, date, date | None]], company: dict[str, list[tuple[int, int]]],
            stages: list[tuple[str, str, int, int]]) -> dict:
    """`own`: read(); `jobs`: BSM AI's (tab, stage, plan, actual); `company`: the columns the score's formulas take
    (fms_feeder.company), {} when they were not read; `stages`: BSM AI's (tab, stage, Plan column, Actual column).
    state: "same" or "differs"; explained: the reasons make up the whole difference; until_end: work done after the last day is not
    counted."""
    out = {"state": "differs", "explained": True, "sheet": None, "ours": None, "start": None, "end": None}
    if not own["start"]:
        return {**out, "reasons": ["The days at its top are wrong, so it counts nothing."]}
    out.update(start=own["start"].isoformat(), end=own["end"].isoformat())
    jobs = [j for j in jobs if own["start"] <= j[2] <= own["end"]]
    mine = _count([j[2:] for j in jobs], own["until"])
    if own["planned"] is None:
        r, c = own["at"]
        cells = [f"{fms_layout.column(c + k)}{r + 1 + i}" for i, k in ((1, 0), (1, 1), (2, 1))]
        return {**out, "ours": _side(mine), "reasons": [f"Its counts ({cells[0]}, {cells[1]} and {cells[2]}) can't be read."]}
    theirs = (own["planned"], own["done"], own["on_time"])
    rows, missed = _count(own["jobs"], own["until"]), _count(own["missed"], own["until"])
    out.update(sheet=_side(theirs), ours=_side(mine), until_end=own["until"] is not None)
    cells = _cells(own, rows)
    if theirs == mine:
        wrong = [c for c in cells if c.startswith("Its score cell")]
        return {**out, "state": "differs" if wrong else "same", "reasons": wrong}
    r, c = own["at"]
    reasons = []
    if missed[0]:
        reasons.append(f"Its columns {fms_layout.column(c + 4)} and {fms_layout.column(c + 5)} stop before the last rows, so {_n(missed[0])} "
                       f"of these days {'is' if missed[0] == 1 else 'are'} not counted.")
    taken, left, unsure = _columns(own, jobs, company, stages)
    reasons += [*taken, *cells]
    whole = tuple(map(sum, zip(rows, missed, _count(left, own["until"])))) == mine
    if not whole and not unsure:
        reasons.append(NOT_ALL if reasons else UNKNOWN)
    return {**out, "explained": whole and not unsure, "reasons": reasons}
