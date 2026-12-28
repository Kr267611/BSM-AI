"""Reads every tab of the FMS systems' sheets to the end once a day and keeps what fms_book understood of it: one book per Google
Sheet, for Ask FMS (fms_sheet_map) and the panel. The sheets are only read, and no rows are kept
(docs/superpowers/specs/2026-12-28-fms-sheet-book-design.md).
"""

import asyncio
import json
import logging
import time

from . import access, db, departments, fms_book, fms_chat, fms_layout
from .errors import ToolInputError

log = logging.getLogger("bsm.fms_shelf")

AGE = 24 * 3600         # seconds until a sheet is read again
AGAIN = 3 * 3600        # until one that did not open is tried again
SHEETS_PER_SYNC = 4     # after each background sync
PAUSE = 5               # seconds between two tabs in the background: Google allows about 60 reads a minute, for everything BSM AI does
MAX_FOUND = 40
MAX_NAMES = 60          # headings of one tab in the list of all tabs
MAX_CHARS = 24_000      # of one tab's columns in a chat answer
BUSY = "Google is busy: it allows only so many reads a minute. Try again in a minute."
ONLY_ALL = "BSM AI opens this sheet with an admin's own Google login, so only people with access to all departments see what is in it."

SCHEMA = """
CREATE TABLE IF NOT EXISTS dept_books (spreadsheet_id TEXT PRIMARY KEY, source TEXT NOT NULL DEFAULT '', book TEXT NOT NULL DEFAULT '',
    version INTEGER NOT NULL DEFAULT 0, read_at DOUBLE PRECISION, error TEXT NOT NULL DEFAULT '', tried_at DOUBLE PRECISION);
"""


def init() -> None:
    db.APP_TABLES.add("dept_books")
    with db.connection() as con:
        con.execute(SCHEMA)


# ---- reading ----------------------------------------------------------------------------------------------

def _sheets(s: dict) -> list[str]:
    """The Google Sheets of a system: its own first, then the linked ones."""
    return list(dict.fromkeys([*([s["spreadsheet_id"]] if s["spreadsheet_id"] else []), *departments.linked_sheets(s)]))


def _systems(status: str = "") -> list[dict]:
    return [s for s in db.rows("SELECT * FROM dept_systems ORDER BY added_at") if status in ("", s["status"])]


def _wanted() -> dict[str, dict]:
    """Every sheet of the rolled-out systems, with the system that opens it: the one it belongs to before one that only links it."""
    out: dict[str, dict] = {}
    for s in _systems(departments.ROLL_OUT):
        for sheet in _sheets(s):
            one = departments.as_sheet(s, sheet)
            if sheet not in out or one["own"] and (not out[sheet]["own"] or one["layout"] and not out[sheet]["layout"]):
                out[sheet] = one
    return out


async def _read(s: dict, pause: float) -> tuple[str, list[dict]]:
    """(where the sheet opened, its tabs): all rows of every tab, one tab after the other, and the formulas of its first and last rows."""
    place, tabs = await departments.open_system(s)
    same = db.rows("SELECT * FROM dept_systems WHERE spreadsheet_id=%s AND layout<>'' AND status=%s", (s["spreadsheet_id"], departments.ROLL_OUT))
    layouts = {tab: layout for x in same for tab, layout in departments.counted(x)}
    first = {}
    for i in range(0, len(tabs), departments.TABS_PER_CALL):
        some = tabs[i:i + departments.TABS_PER_CALL]
        first.update(zip(some, await departments.CELLS(place, [departments._area(t, f"A1:ZZ{fms_layout.TOP_ROWS}") for t in some])))
    heads = {t: fms_book.heading(values, layouts[t]["header_row"] if t in layouts else 0) for t, (values, _) in first.items()}
    pages = []
    for t in tabs:
        await asyncio.sleep(pause)
        try:
            values = await departments.READER({**place, "tab": t})
        except Exception as e:  # noqa: BLE001 - the other tabs are still worth knowing
            if departments._too_fast({"error": str(e)}):
                raise
            log.info("Tab %s of sheet %s not read: %s", t, s["spreadsheet_id"], e)
            pages.append(fms_book.unread(t))
            continue
        pages.append(await asyncio.to_thread(fms_book.page, t, values, heads[t], layouts.get(t)))
    below = [p for p in pages if p["last_row"] > fms_layout.TOP_ROWS]
    last = {}
    for i in range(0, len(below), departments.TABS_PER_CALL):
        some = below[i:i + departments.TABS_PER_CALL]
        start = [max(fms_layout.TOP_ROWS + 1, p["last_row"] - 1) for p in some]
        got = await departments.CELLS(place, [departments._area(p["tab"], f"A{a}:ZZ{p['last_row']}") for p, a in zip(some, start)])
        last.update((p["tab"], list(enumerate(formulas, a))) for p, a, (_, formulas) in zip(some, start, got))
    for p in pages:
        values, formulas = first[p["tab"]]
        fms_book.explain(p, [*enumerate(formulas, 1), *last.get(p["tab"], [])], heads, values)
    return place["source"], fms_book.bind(pages)


def _keep(sheet: str, **cols) -> None:
    names = list(cols)
    db.execute(f"INSERT INTO dept_books (spreadsheet_id, {', '.join(names)}) VALUES (%s, {', '.join(['%s'] * len(names))}) "
               f"ON CONFLICT (spreadsheet_id) DO UPDATE SET {', '.join(f'{n}=EXCLUDED.{n}' for n in names)}", (sheet, *cols.values()))


async def _shelve(s: dict, pause: float = 0) -> None:
    """Read one sheet and keep its book. ValueError when it does not open; what was known of it stays."""
    try:
        source, pages = await _read(s, pause)
    except Exception as e:
        if not departments._too_fast({"error": str(e)}):
            _keep(s["spreadsheet_id"], error=str(e), tried_at=time.time())
        raise
    now = time.time()
    _keep(s["spreadsheet_id"], source=source, book=json.dumps(pages), version=fms_book.VERSION, read_at=now, error="", tried_at=now)


async def read_due(limit: int = SHEETS_PER_SYNC) -> int:
    """Read the sheets where that is longest ago, each at most once a day. The answer: how many were read. When Google says it is
    too much, the rest waits for the next sync."""
    wanted = _wanted()
    db.execute("DELETE FROM dept_books WHERE NOT spreadsheet_id = ANY(%s)", ([x for s in _systems() for x in _sheets(s)],))
    known = {r["spreadsheet_id"]: r for r in db.rows("SELECT spreadsheet_id, version, error, tried_at FROM dept_books")}
    now = time.time()

    def rested(sheet: str) -> bool:
        k = known.get(sheet)
        return not k or k["tried_at"] < now - (AGAIN if k["error"] else AGE) or not k["error"] and k["version"] < fms_book.VERSION
    read = 0
    for sheet in sorted(filter(rested, wanted), key=lambda x: known[x]["tried_at"] if x in known else 0)[:limit]:
        try:
            await _shelve(wanted[sheet], PAUSE)
            read += 1
        except Exception as e:  # noqa: BLE001 - the other sheets are still read
            log.info("Sheet %s not read: %s", sheet, e)
            if departments._too_fast({"error": str(e)}):
                break
    return read


async def read(system_id: str) -> bool:
    """Read all sheets of a system now. Whether every one opened; ValueError when Google is busy."""
    s = departments._system(system_id)
    fine = True
    for sheet in _sheets(s):
        try:
            await _shelve(departments.as_sheet(s, sheet))
        except Exception as e:  # noqa: BLE001 - kept with the sheet, and shown there
            if departments._too_fast({"error": str(e)}):
                raise ValueError(BUSY) from e
            fine = False
    return fine


# ---- who may see what ---------------------------------------------------------------------------------------

def _books() -> dict[str, dict]:
    return {r["spreadsheet_id"]: {**r, "tabs": json.loads(r["book"] or "[]")} for r in db.rows("SELECT * FROM dept_books")}


def _closed(who: access.Person, sheet: str, source: str) -> str:
    """Why this person may not see this sheet's book, or "". As in fms_sheet_tab: a sheet that is only linked and opens only with the
    admin's own login is for people with all departments."""
    if departments.sheet_closed_to(who, sheet):
        return "That sheet belongs to another department, which this person may not see."
    if source == "mine" and not who.all_departments and not any(s["spreadsheet_id"] == sheet and who.sees(s["department_id"]) for s in _systems()):
        return ONLY_ALL
    return ""


def _names(who: access.Person) -> dict[str, str]:
    """What to call another sheet: by its system, when this person may see that."""
    out = {}
    for s in _systems():
        if who.sees(s["department_id"]):
            for sheet in _sheets(s):
                if sheet not in out or sheet == s["spreadsheet_id"]:
                    out[sheet] = f"the sheet of {s['name']}"
    if master := departments.master().get("spreadsheet_id"):
        out[master] = "the company's list of systems"
    return out


def _open_tabs(tabs: list[dict], sheet: str, names: dict[str, str]) -> list[dict]:
    """The tabs with names instead of the ids of other Google Sheets."""
    out = []
    for t in tabs:
        others = [names.get(x, "another Google Sheet") if x != sheet else "this sheet itself" for x in t.get("sheets", [])]
        others = others or (["another Google Sheet"] if t.get("elsewhere") else [])
        out.append({**{k: v for k, v in t.items() if k not in ("sheets", "elsewhere")}, "other_sheets": list(dict.fromkeys(others))})
    return out


def _readers(sheet: str, books: dict[str, dict], who: access.Person) -> list[str]:
    """The systems whose own sheets take data from this one."""
    return [s["name"] for s in _systems() if s["spreadsheet_id"] and s["spreadsheet_id"] != sheet and who.sees(s["department_id"])
            and any(sheet in t.get("sheets", []) for t in books.get(s["spreadsheet_id"], {}).get("tabs", []))]


def of_system(system_id: str, who: access.Person) -> dict:
    """Every tab of every sheet of a system, for the panel."""
    s = departments._system(system_id)
    sheets, books, names, out = _sheets(s), _books(), _names(who), []
    for i, sheet in enumerate(sheets, 1):
        b = books.get(sheet) or {"source": "", "read_at": None, "error": "", "tabs": []}
        closed = _closed(who, sheet, b["source"])
        out.append({"sheet": f"{i} of {len(sheets)}" if len(sheets) > 1 else "", "at": None if closed else b["read_at"], "error": closed or b["error"],
                    "tabs": [] if closed else _open_tabs(b["tabs"], sheet, names), "used_by_systems": [] if closed else _readers(sheet, books, who)})
    return {"sheets": out}


# ---- fms_sheet_map ------------------------------------------------------------------------------------------

DESCRIPTION = (
    "What BSM AI understood of every tab of the systems' Google Sheets, read to the last row once a day. With 'system': all its tabs, what each is "
    "for, how many rows and which columns it has, which tabs it takes data from and which use it. With 'system' and 'tab': every column with what it "
    "holds and how it is worked out, the formula told with the headings. With 'find': where a word is in all sheets this person may see (tab names, "
    "headings, repeated words, formulas), e.g. which sheet has a party's rate. For the cells of today: fms_sheet_tab, fms_sheet_rows.")
SCHEMA_IN = {"type": "object", "additionalProperties": False, "properties": {
    "system": {**fms_chat._SYSTEM, "description": "System (sheet) name; may stay empty with 'find'"}, "sheet": fms_chat._SHEET,
    "tab": {"type": "string", "description": "Tab name, or part of it: its columns and their logic"},
    "find": {"type": "string", "description": "Words to look for, e.g. 'party rate' or 'holidays'"}}}


def _short(t: dict) -> dict:
    """One tab in the list of all tabs."""
    names = fms_book.brief([c["name"] for c in t["columns"]])
    out = {"tab": t["tab"], "is": t["is"], "rows": t["rows"], "columns": names[:MAX_NAMES], "more_columns": max(0, len(names) - MAX_NAMES), "lines": t.get("lines"),
           "from": t.get("from"), "used_by": t.get("used_by"), "other_sheets": t["other_sheets"],
           "broken_cells": sum(c.get("errors", 0) for c in t["columns"])}
    return {k: v for k, v in out.items() if v or k in ("tab", "is", "rows")}


def _whole(t: dict) -> dict:
    """One tab with all its columns, as far as they fit into an answer."""
    columns, size = [], 0
    for c in t["columns"]:
        size += len(json.dumps(c, ensure_ascii=False))
        if size > MAX_CHARS:
            break
        columns.append(c)
    left = [c["name"] for c in t["columns"][len(columns):]]
    return {**t, "columns": columns, **({"not_shown": left, "note": "For the columns in not_shown use find with their name."} if left else {})}


def _hits(t: dict, words: list[str]) -> list[tuple[int, dict]]:
    """Where all these words are in a tab, best first: (0 heading, 1 tab name, 2 a repeated word or a line, 3 the logic; what to show)."""
    def has(*texts) -> bool:
        return all(w in " ".join(map(str, texts)).casefold() for w in words)
    out = [(1, {})] if has(t["tab"], t["is"]) else []
    for c in t["columns"]:
        show = {k: c[k] for k in ("col", "name", "holds", "values", "how") if c.get(k)}
        if has(c["name"]):
            out.append((0, show))
        elif has(*c.get("values", [])):
            out.append((2, show))
        elif has(c["how"], c.get("formula", "")):
            out.append((3, {**show, **({"formula": c["formula"]} if "formula" in c else {})}))
    return out + [(2, {"line": x}) for x in t.get("lines") or [] if has(x)]


def _find(want: str, systems: list[dict], who: access.Person) -> dict:
    words, books, names = want.casefold().split(), _books(), _names(who)
    found, seen = [], set()
    for s in systems:
        for sheet in _sheets(s):
            if sheet in seen or sheet not in books or _closed(who, sheet, books[sheet]["source"]):
                continue
            seen.add(sheet)
            for t in _open_tabs(books[sheet]["tabs"], sheet, names):
                found += [(rank, {"system": s["name"], "tab": t["tab"], "is": t["is"], **show}) for rank, show in _hits(t, words)]
    found.sort(key=lambda x: x[0])
    more = len(found) - MAX_FOUND
    return {"found": [f for _, f in found[:MAX_FOUND]], "sheets_looked_in": len(seen), **({"more": more} if more > 0 else {})}


async def fms_sheet_map(args: dict) -> dict:
    who, mine = access.CURRENT.get(), fms_chat._mine()
    name, find, tab = (str(args.get(k) or "").strip() for k in ("system", "find", "tab"))
    if not name and not find:
        raise ToolInputError("Give system or find.")
    if not name:
        return await asyncio.to_thread(_find, find, [s for s in fms_chat._systems(mine) if s["status"] == departments.ROLL_OUT], who)
    own = fms_chat._system(args, mine)
    s = fms_chat._sheet_of(own, args)
    sheet = s["spreadsheet_id"]
    if not (b := _books().get(sheet)) or not b["tabs"] and not b["error"]:
        try:
            await fms_chat._open(s)  # first as this person may open it, before the admin's login reads it for the book
            await _shelve(s)
        except ToolInputError:
            raise
        except Exception as e:  # noqa: BLE001 - tell the model why, not a stack trace
            raise ToolInputError(BUSY if departments._too_fast({"error": str(e)}) else f"The sheet of {s['name']} could not be read: {e}") from e
        b = _books()[sheet]
    if closed := _closed(who, sheet, b["source"]):
        raise ToolInputError(closed)
    if find:
        return await asyncio.to_thread(_find, find, [own], who)
    if not b["tabs"]:
        raise ToolInputError(f"The sheet of {s['name']} did not open: {b['error'].removeprefix('The sheet did not open. ')}")
    tabs = _open_tabs(b["tabs"], sheet, _names(who))
    base = {"system": s["name"], **({"sheet": s["which"]} if s["which"] else {}), "read": f"{(time.time() - b['read_at']) / 3600:.0f} hours ago"}
    if tab:
        want = fms_chat._find_tab([t["tab"] for t in tabs], tab)
        return {**base, **_whole(next(t for t in tabs if t["tab"] == want))}
    return {**base, "tabs": [_short(t) for t in tabs], "used_by_systems": _readers(sheet, _books(), who)}
