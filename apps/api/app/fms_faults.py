"""What is wrong in an FMS sheet: cells that no job can be read from, and a company score that counts other things than its
stages. Pure: works on grids of cells; fms_fix reads them and offers this to the chat."""

from datetime import date

from . import fms_feeder, fms_layout
from .fms_layout import column

MAX_CELLS = 8     # cells named per fault
EARLY = 300       # an Actual this many days before its Plan has a wrong month or year
AHEAD = 1100      # checklists are planned for some years at once
NOT_COUNTED, PENDING = "these jobs are not counted", "these jobs count as pending"


def _kind(value, day: date | None, plan: date | None, actual: bool, today: date) -> tuple[str, str] | None:
    """(what is wrong, what it does to the score) of one Plan or Actual cell; `plan`: the Plan date of an Actual cell."""
    text = " ".join(str("" if value is None else value).split())
    if day:
        if not actual:
            return ("a Plan date more than three years ahead", "nobody will be asked for the job") if (day - today).days > AHEAD else None
        if day > today:
            return "an Actual date in the future", "the job counts as done"
        if plan and (plan - day).days > EARLY:
            return f"an Actual date more than {EARLY} days before its Plan", "the job counts as done on time"
        return None
    effect = PENDING if actual else NOT_COUNTED
    if actual and not plan:
        return None  # no job without a Plan date
    if text.startswith("#"):
        return f"formula error {text}", effect
    if fms_layout.broken(value):
        return "not a date", effect
    if actual and text.lower() not in fms_layout.NO_VALUE and not fms_layout.days_only(value):
        return f"a word in place of a date: {text[:30]}", effect
    return None


def find(values: list[list], layout: dict, today: date) -> list[dict]:
    """The faults of one tab, those with the most cells first; the ones of its headings before them."""
    head = values[layout["header_row"] - 1]
    out = [{"fault": "the heading is empty", "stage": x["stage"], "cells": [{"cell": x["cell"]}],
            "effect": "BSM AI reads the dates below it; the sheet's own formulas may not"} for x in layout.get("no_heading", [])]
    out += [{"fault": "the stage has no Actual column", "stage": s, "effect": "its jobs are not scored"} for s in layout.get("left_out", [])]
    order = fms_layout.dates_order(values, layout)
    found: dict[tuple, dict] = {}
    for s in layout["stages"]:
        for r in range(layout["data_row"] - 1, len(values)):
            row = values[r]
            cell = {k: row[s[k]] if s[k] < len(row) else "" for k in ("plan_col", "actual_col")}
            plan, done = (fms_layout.parse_date(cell[k], order) for k in ("plan_col", "actual_col"))
            for key, day in (("plan_col", plan), ("actual_col", done)):
                kind = _kind(cell[key], day, plan if key == "actual_col" else None, key == "actual_col", today)
                if not kind:
                    continue
                c = s[key]
                f = found.setdefault((c, kind[0].casefold()), {
                    "fault": kind[0], "column": column(c), "stage": s["name"], "heading": " ".join(str(head[c]).split()) if c < len(head) else "",
                    "count": 0, "cells": [], "effect": kind[1]})
                f["count"] += 1
                if len(f["cells"]) < MAX_CELLS:
                    shown = {} if kind[0].startswith("formula error") else {"text": day.isoformat() if day else str(cell[key]).strip()[:40]}
                    f["cells"].append({"cell": f"{column(c)}{r + 1}", **shown,
                                       **({"planned": plan.isoformat()} if key == "actual_col" and plan and shown else {})})
    return out + sorted(found.values(), key=lambda f: -f["count"])


def _pair(pair: tuple[int, int], head: list) -> str:
    names = [" ".join(str(head[c]).split()) if c < len(head) else "" for c in pair]
    return f"{column(pair[0])}:{column(pair[1])} ({', '.join(n or 'no heading' for n in names)})"


def score(company: dict[str, list[tuple[int, int]]], tabs: dict[str, tuple[dict, list[list]]], counted: list[str]) -> list[dict]:
    """Where the company's own score formulas (fms_feeder.company) and the stages differ. `tabs`: layout and cells of the
    tabs in `counted`, those that BSM AI counts."""
    if not company:
        return []
    out = []
    for tab in counted:
        if tab not in company:
            out.append({"fault": "the company's own score does not count this tab, BSM AI does", "tab": tab})
            continue
        layout, grid = tabs[tab]
        head, right = grid[layout["header_row"] - 1], fms_layout.pairs(layout)
        slips = [p for p in company[tab] if p not in right]
        for s in layout["stages"]:
            pair = (s["plan_col"], s["actual_col"])
            if pair in company[tab]:
                continue
            if slip := next((p for p in slips if set(p) & set(pair)), None):
                slips.remove(slip)
                out.append({"fault": "the company's own score reads the wrong columns", "tab": tab, "stage": s["name"],
                            "reads": _pair(slip, head), "should_read": _pair(pair, head)})
            else:
                out.append({"fault": "the company's own score does not count this stage", "tab": tab, "stage": s["name"],
                            "columns": f"{column(pair[0])}:{column(pair[1])}"})
        out += [{"fault": "the company's own score counts columns that are no stage", "tab": tab, "reads": _pair(p, head)} for p in slips]
    return out + [{"fault": "the company's own score counts this tab, BSM AI does not", "tab": t} for t in company if t not in counted]


def score_errors(tab: str, top: list[list]) -> list[dict]:
    """Formula errors among the scores at the top of the company's own score tab."""
    found: dict[str, list[dict]] = {}
    for r, row in enumerate(top[:fms_feeder.SCAN_ROWS]):
        for c, v in enumerate(row):
            if isinstance(v, str) and v.startswith("#") and v.rstrip("!?").isupper() or v == "#N/A":
                found.setdefault(v, []).append({"cell": f"{column(c)}{r + 1}"})
    return [{"fault": f"the company's own score shows {v}", "tab": tab, "count": len(cells), "cells": cells[:MAX_CELLS]}
            for v, cells in found.items()]
