"""An in-memory Google Sheet for sheet-edit tests (sample data only)."""
import re
from datetime import date

SAMPLE = [["Name", "Score", "Status", "Total"], ["Asha", "75", "Active", "=B2*2"], ["Bala", "45", "Active", ""],
          ["Chetan", "49", "Review", ""]]


def _col(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def _parse(rng: str) -> tuple[str, int, int, int | None, int | None]:
    tab, _, cells = rng.rpartition("!")
    tab = tab.strip("'").replace("''", "'")
    m = re.match(r"([A-Z]+)(\d+)(?::([A-Z]+)(\d*))?$", cells)
    r0, c0 = int(m.group(2)) - 1, _col(m.group(1))
    if m.group(3) is None:
        return tab, r0, c0, r0, c0
    return tab, r0, c0, (int(m.group(4)) - 1 if m.group(4) else None), _col(m.group(3))


def _raw(shown: str, as_text: bool = False):
    """The value behind what a cell shows: a number, or the day number of a date."""
    if re.fullmatch(r"-?\d+(\.\d+)?", shown):
        return float(shown)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", shown) and not as_text:
        return (date.fromisoformat(shown) - date(1899, 12, 30)).days
    return shown


class FakeSheetIO:
    def __init__(self, grid=None, name="Sample Scoring", sid="s1", tab="Sheet1"):
        self.sheets = {sid: {"name": name, "tabs": {tab: [list(r) for r in (grid or SAMPLE)]}}}
        self.fail = None  # "before" | "after" | "partial": raise from set()
        self.set_calls = 0
        self.plain_text = False  # the cells are formatted as Plain text: a date stays a text

    def grid(self, sid="s1", tab="Sheet1"):
        return self.sheets[sid]["tabs"][tab]

    def cell(self, a1, sid="s1"):
        tab, r, c, _, _ = _parse(a1)
        g = self.grid(sid, tab)
        return g[r][c] if r < len(g) and c < len(g[r]) else ""

    def put(self, a1, value, sid="s1"):
        tab, r, c, _, _ = _parse(a1)
        g = self.grid(sid, tab)
        while len(g) <= r:
            g.append([])
        while len(g[r]) <= c:
            g[r].append("")
        g[r][c] = value

    async def find(self, name_or_id):
        q = name_or_id.strip().lower()
        return [{"id": sid, "name": s["name"]} for sid, s in self.sheets.items()
                if sid == name_or_id or q in s["name"].lower()]

    async def tabs(self, sid):
        return [{"tab": t} for t in self.sheets[sid]["tabs"]]

    async def get(self, sid, ranges):
        out = []
        for rng in ranges:
            tab, r0, c0, r1, c1 = _parse(rng)
            g = self.grid(sid, tab)
            r1 = len(g) - 1 if r1 is None else r1
            c1 = max((len(r) for r in g), default=1) - 1 if c1 is None else c1
            rows = [[(g[r][c] if r < len(g) and c < len(g[r]) else "") for c in range(c0, c1 + 1)]
                    for r in range(r0, r1 + 1)]
            shown = [[("CALC" if str(v).startswith("=") else str(v)) for v in row] for row in rows]
            raw = [[_raw(v, self.plain_text) for v in row] for row in shown]
            out.append({"range": rng, "values": shown, "formulas": [[str(v) for v in row] for row in rows], "raw": raw})
        return {"ranges": out}

    async def set(self, sid, data):
        self.set_calls += 1
        if self.fail == "before":
            raise TimeoutError("Google did not answer within 60 seconds")
        n = len(data) // 2 if self.fail == "partial" else len(data)
        for d in data[:n]:
            self.put(d["range"], d["values"][0][0], sid)
        if self.fail in ("after", "partial"):
            raise TimeoutError("Google did not answer within 60 seconds")
        return {"updated_cells": n}
