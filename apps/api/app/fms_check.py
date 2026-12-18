"""FMS panel: reading a doer's company scoring tab (like "Task Count") so BSM AI's counts can be checked against it.
Pure: no database. The tab has From/To dates near the top, a header row with Planned / Actual / Late / On time /
Pending / Scoring columns, and one row per system.
"""

import re

from .fms_layout import parse_date

COUNTS = ("planned", "actual", "late", "on_time", "pending")
NAMES_HI = {"planned": "Planned", "actual": "Actual", "late": "Late", "on_time": "On time", "pending": "Pending"}


def _text(v) -> str:
    return " ".join(str(v if v is not None else "").split())


def _cell(values: list[list], r: int, c: int):
    return values[r][c] if 0 <= r < len(values) and 0 <= c < len(values[r]) else ""


def _label(text: str) -> str | None:
    """Which count a header cell holds. Order matters: 'Activities done -On time' also says 'done'."""
    t = re.sub(r"\s+", " ", text.lower().replace("-", " ")).strip()
    if "scor" in t:
        return "scoring"
    if "pending" in t:
        return "pending"
    if "on time" in t or "ontime" in t:
        return "on_time"
    if "late" in t:
        return "late"
    if "planned" in t or "plan" in t.split():
        return "planned"
    if "actual" in t:
        return "actual"
    return None


def _date_near(values: list[list], r: int, c: int):
    for rr, cc in ((r, c + 1), (r, c + 2), (r, c + 3), (r + 1, c)):
        if (d := parse_date(_cell(values, rr, cc))) is not None:
            return d
    return None


def _dates(values: list[list]):
    found = {}
    for r in range(min(6, len(values))):
        for c in range(len(values[r])):
            t = _text(values[r][c]).lower().rstrip(":").strip()
            if t in ("from", "to", "from date", "to date") and t.split()[0] not in found:
                if (d := _date_near(values, r, c)) is not None:
                    found[t.split()[0]] = d
    if "from" not in found or "to" not in found:
        raise ValueError("No From and To dates found at the top of the scoring tab")
    if found["from"] > found["to"]:
        raise ValueError("The From date is after the To date")
    return found["from"], found["to"]


def _number(v) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    t = _text(v).replace(",", "").rstrip("%")
    try:
        return float(t)
    except ValueError:
        return None


def normal(name: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", str(name or "").lower()).split())


def read_scoring(values: list[list]) -> dict:
    date_from, date_to = _dates(values)
    header_row, cols = None, {}
    for r in range(min(15, len(values))):
        found: dict[str, int] = {}
        for c, v in enumerate(values[r]):
            lab = _label(_text(v))
            if lab and lab not in found:
                found[lab] = c
        if sum(1 for k in COUNTS if k in found) >= 4:
            header_row, cols = r, found
            break
    if header_row is None or any(k not in cols for k in COUNTS):
        missing = [NAMES_HI[k] for k in COUNTS if k not in cols] if header_row is not None else list(NAMES_HI.values())
        raise ValueError(f"Column not found in the scoring tab: {', '.join(missing)}")
    first = min(cols.values())
    rows = []
    for r in range(header_row + 1, len(values)):
        name = next((t for c in range(first - 1, -1, -1)
                     if (t := _text(_cell(values, r, c))) and _number(t) is None), "")
        if not name:
            continue
        nums = {k: _number(_cell(values, r, c)) for k, c in cols.items()}
        broken = any("#" in _text(_cell(values, r, c)) for c in cols.values()) or any(nums[k] is None for k in COUNTS)
        rows.append({"row": r + 1, "name": name,
                     **{k: (int(nums[k]) if nums[k] is not None else None) for k in COUNTS},
                     "scoring": nums.get("scoring"), "flag": "ref" if broken else ""})
    seen: dict[str, int] = {}
    for x in rows:
        seen[normal(x["name"])] = seen.get(normal(x["name"]), 0) + 1
    for x in rows:
        if not x["flag"] and seen[normal(x["name"])] > 1:
            x["flag"] = "twice"
    return {"date_from": date_from, "date_to": date_to, "rows": rows}
