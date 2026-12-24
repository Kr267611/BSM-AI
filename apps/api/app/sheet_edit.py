"""Sheet edits in plain language: preview -> one approval card -> apply, with a log and Undo.

The model never writes a cell address. `preview` finds the real cells (sheet_plan.build), saves a plan and
returns its table. `apply` takes only the plan id: it checks who is asking, checks nothing changed since the
card, writes exactly the saved cells, reads them back and logs every change so it can be undone.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import time
import uuid
from contextvars import ContextVar
from dataclasses import asdict
from typing import Protocol

from . import fms_layout, google_login, mcp_hub, store
from .sheet_plan import NeedsInput, build, norm

log = logging.getLogger(__name__)

SERVER = "gdrive"  # the MCP server holding the shared-folder sheets
PLAN_TTL = 15 * 60
MAX_PREVIEWS = 3
ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}(\s+\d{1,2}:\d{2}(:\d{2})?)?")
ERRORS = {"#REF!", "#ERROR!", "#VALUE!", "#DIV/0!", "#N/A", "#NAME?", "#NUM!", "#NULL!"}
NEED_GOOGLE = "Sign in with Google to change sheets"
NEED_DRIVE = "Connect your Google Drive on the Connectors page first"

# Per agent run: {"run_id": str, "previews": int}. Set by the orchestrator.
RUN: ContextVar[dict | None] = ContextVar("sheet_edit_run", default=None)

MESSAGES = {
    "stale": "The sheet changed after the card was made; nothing was written. Make a new preview.",
    "expired": "This card is more than 15 minutes old; nothing was written. Make a new preview.",
    "rejected": "The user cancelled this change. Do not run it again.",
    "missing": "Plan not found. Run sheet_edit_preview first.",
    "unknown": "Some cells were written and some were not. Check the sheet; you can Undo from the Drive changes page.",
}


class SheetIO(Protocol):
    async def find(self, name_or_id: str) -> list[dict]: ...
    async def tabs(self, sid: str) -> list[dict]: ...
    async def get(self, sid: str, ranges: list[str]) -> dict: ...
    async def set(self, sid: str, data: list[dict]) -> dict: ...


class McpSheetIO:
    """The shared-folder sheets, through the gdrive MCP server (service account)."""

    async def find(self, name_or_id: str) -> list[dict]:
        out = await mcp_hub.call("gdrive", "drive_list", {"name_contains": name_or_id, "limit": 200})
        hits = [{"id": f["id"], "name": f["name"]} for f in out.get("files", []) if f.get("type") == "Google Sheet"]
        if hits:
            return hits
        try:
            info = await mcp_hub.call("gdrive", "sheet_info", {"spreadsheet_id": name_or_id})
            return [{"id": name_or_id, "name": info.get("title") or info.get("name") or name_or_id}]
        except Exception:
            return []

    async def tabs(self, sid: str) -> list[dict]:
        return (await mcp_hub.call("gdrive", "sheet_info", {"spreadsheet_id": sid})).get("tabs", [])

    async def get(self, sid: str, ranges: list[str]) -> dict:
        return await mcp_hub.call("gdrive", "sheet_cells_get", {"spreadsheet_id": sid, "ranges": ranges})

    async def set(self, sid: str, data: list[dict]) -> dict:
        return await mcp_hub.call("gdrive", "sheet_cells_set", {"spreadsheet_id": sid, "data": data})


# The sheets the agent edits; tests swap in a fake.
IO: SheetIO = McpSheetIO()


# ---- helpers ----------------------------------------------------------------

def can_write(email: str) -> str | None:
    """None when this person may apply/undo sheet edits, else the message to show."""
    if not email:
        return NEED_GOOGLE
    if not google_login.drive_connected(email):
        return NEED_DRIVE
    return None


def _q(tab: str) -> str:
    return "'" + tab.replace("'", "''") + "'"


def _number(v) -> float | None:
    try:
        return float(str(v).replace(",", "").replace("₹", "").strip())
    except ValueError:
        return None


def _same_day(a, b) -> bool:
    """One is a date as BSM AI writes it (2026-12-05), the other the same date as this sheet shows it (05/12/2026)."""
    if not (ISO_DAY.fullmatch(str(a).strip()) or ISO_DAY.fullmatch(str(b).strip())):
        return False
    days = [{fms_layout.parse_date(x, order) for order in (False, True)} - {None} for x in (a, b)]
    return bool(days[0] & days[1])


def _eq(a, b) -> bool:
    if norm(a) == norm(b) or _same_day(a, b):
        return True
    x, y = _number(a), _number(b)
    return x is not None and y is not None and x == y


def _state(r: dict) -> tuple[str, str]:
    """(shown value, formula text) of a one-cell range result."""
    def first(grid):
        return str(grid[0][0]) if grid and grid[0] else ""
    return first(r.get("values")), first(r.get("formulas"))


def _is(state: tuple[str, str], value: str, formula: str = "") -> bool:
    shown, form = state
    if formula:
        return form.strip() == formula.strip()
    if str(value).startswith("="):
        return form.strip() == str(value).strip()
    return not form.startswith("=") and _eq(shown, value)


def _plan(plan_id: str) -> dict | None:
    r = store.rows("SELECT * FROM sheet_plans WHERE plan_id=%s", (plan_id,))
    if not r:
        return None
    p = r[0]
    p["cells"], p["warnings"] = json.loads(p["cells"]), json.loads(p["warnings"] or "[]")
    p["receipt"] = json.loads(p["receipt"]) if p.get("receipt") else None
    return p


def _set_status(plan_id: str, status: str, receipt: dict | None = None) -> None:
    store.execute("UPDATE sheet_plans SET status=%s, receipt=COALESCE(%s, receipt) WHERE plan_id=%s",
                  (status, json.dumps(receipt) if receipt else None, plan_id))


def _insert_changes(rows: list[tuple]) -> None:
    for r in rows:
        store.execute("INSERT INTO sheet_changes (id, plan_id, run_id, user_email, spreadsheet_id, tab, cell, "
                      "before_value, before_formula, after, at, undone_at, undo_of) "
                      "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NULL,%s) ON CONFLICT (id) DO NOTHING", r)


def _save_log(rows: list[tuple]) -> None:
    """The sheet is already written: retry only the log, never the write."""
    for attempt in range(3):
        try:
            _insert_changes(rows)
            return
        except Exception as e:
            log.warning("sheet_changes save failed (try %s): %s", attempt + 1, e)
    log.error("sheet_changes could not be saved for %s cells", len(rows))


def _after_write(sid: str) -> None:
    for hook in mcp_hub.AFTER_WRITE:
        try:
            asyncio.get_running_loop().create_task(hook("gdrive", "sheet_cells_set", {"spreadsheet_id": sid}))
        except RuntimeError:
            pass


def _rows_line(cells: list[dict]) -> str:
    seen = []
    for c in cells:
        label = f"{c['key']} (row {c['row']})"
        if label not in seen:
            seen.append(label)
    more = f" +{len(seen) - 5} more" if len(seen) > 5 else ""
    return "Rows found: " + ", ".join(seen[:5]) + more


# ---- preview ----------------------------------------------------------------

FMS_SHEET_CLOSED = "This is an FMS sheet of a department this person has no access to. Tell them to ask their admin."


def _run() -> dict:
    run = RUN.get()
    if run is None:
        run = {"run_id": "", "previews": 0}
        RUN.set(run)
    return run


def previews_left() -> int:
    """How many more previews this answer may make; after that the bot must ask the person."""
    return MAX_PREVIEWS - _run()["previews"]


def save_plan(sheet: dict, tab: str, cells: list[dict], warnings: list[str], user_email: str, source: str) -> str:
    """Keep the exact cells of a card until the person approves it. `sheet`: {"id", "name"}."""
    plan_id = uuid.uuid4().hex[:12]
    body = json.dumps(cells, ensure_ascii=False)
    now = time.time()
    store.execute("INSERT INTO sheet_plans (plan_id, run_id, user_email, spreadsheet_id, spreadsheet_name, tab, "
                  "cells, warnings, plan_hash, status, created_at, expires_at, receipt, source) "
                  "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,'pending',%s,%s,NULL,%s)",
                  (plan_id, _run()["run_id"], user_email or "", sheet["id"], sheet["name"], tab, body,
                   json.dumps(warnings, ensure_ascii=False), hashlib.sha256(body.encode()).hexdigest(), now,
                   now + PLAN_TTL, source))
    return plan_id


async def preview(args: dict, io: SheetIO, user_email: str = "", source: str = "shared") -> dict:
    """source: "shared" (company folder, service account) or "mine" (the person's own Drive)."""
    run = _run()
    if run["previews"] >= MAX_PREVIEWS:
        return {"status": "needs_input", "reason": "too_many_previews", "options": [],
                "steps": ["Tried 3 times; ask the user directly what to change"]}
    run["previews"] += 1

    def need(reason: str, options: list[str], steps: list[str]) -> dict:
        return {"status": "needs_input", "reason": reason, "options": options, "steps": steps}

    name = str(args.get("spreadsheet") or "").strip()
    if not name:
        return need("sheet_none", [], ["No sheet name given"])
    found = await io.find(name)
    exact = [f for f in found if norm(f["name"]) == norm(name) or f["id"] == name]
    found = exact or found
    if not found:
        return need("sheet_none", [], [f"No sheet named '{name}'"])
    if len(found) > 1:
        return need("sheet_ambiguous", [f["name"] for f in found], ["Several sheets have this name"])
    sheet = found[0]
    from . import access, departments  # here: departments reads sheets through modules that import this one
    if source == "shared" and await asyncio.to_thread(departments.sheet_closed_to, access.CURRENT.get(), sheet["id"]):
        return {"status": "not_allowed", "message": FMS_SHEET_CLOSED, "steps": [FMS_SHEET_CLOSED]}

    tabs = [t["tab"] for t in await io.tabs(sheet["id"])]
    want = str(args.get("tab") or "").strip()
    tab = next((t for t in tabs if norm(t) == norm(want)), None) if want else (tabs[0] if tabs else None)
    if tab is None:
        return need("tab", tabs, [f"Tab '{want}' not found"])
    steps = [f"Reading sheet: {sheet['name']} › {tab}"]

    header_row = int(args.get("header_row") or 1)
    got = (await io.get(sheet["id"], [f"{_q(tab)}!A{header_row}:ZZ"]))["ranges"][0]
    values, formulas, raw = got.get("values") or [[]], got.get("formulas") or [[]], got.get("raw") or [[]]
    header = [str(h) for h in (values[0] if values else [])]
    result = build(_q(tab), header, values[1:], raw[1:], formulas[1:], header_row, args.get("changes") or [])
    if isinstance(result, NeedsInput):
        return need(result.reason, result.options, steps + [f"Stopped: {result.reason}"])
    cells, warnings = result
    if not cells:
        return need("rows_none", [], steps + ["No rows found"])

    cell_dicts = [asdict(c) for c in cells]
    used = []
    for c in cell_dicts:
        if c["column"] not in used:
            used.append(c["column"])
    steps += ["Columns found: " + ", ".join(used), _rows_line(cell_dicts), f"Card ready: {len(cells)} changes"]

    plan_id = save_plan(sheet, tab, cell_dicts, warnings, user_email, source)
    return {"status": "ready", "plan_id": plan_id, "spreadsheet": sheet["name"], "tab": tab, "rows": cell_dicts,
            "count": len(cells), "warnings": warnings, "steps": steps,
            "next": "Now pass this plan_id to sheet_edit_apply; the user approves it on the card."}


def card(plan_id: str) -> dict | None:
    p = _plan(plan_id)
    if not p:
        return None
    return {"plan_id": plan_id, "spreadsheet": p["spreadsheet_name"], "tab": p["tab"], "rows": p["cells"],
            "count": len(p["cells"]), "warnings": p["warnings"]}


def reject(plan_id: str) -> None:
    store.execute("UPDATE sheet_plans SET status='rejected' WHERE plan_id=%s AND status='pending'", (plan_id,))


# ---- apply ------------------------------------------------------------------

def _ended(p: dict) -> dict:
    """A plan that is no longer pending: its receipt, or why nothing is written now."""
    if p["status"] == "applied" and p["receipt"]:
        return p["receipt"]
    status = "unknown" if p["status"] == "applying" else p["status"]
    return {"status": status, "message": MESSAGES.get(status, status), "steps": [MESSAGES.get(status, status)]}


async def apply(args: dict, io: SheetIO, user_email: str, source: str = "shared") -> dict:
    plan_id = str(args.get("plan_id") or "")
    refused = can_write(user_email)
    if refused:
        return {"status": "not_allowed", "message": refused, "steps": [refused]}
    p = _plan(plan_id)
    if p and (p.get("source") or "shared") != source:  # a plan is written only where it was made
        p = None
    if not p:
        return {"status": "missing", "message": MESSAGES["missing"], "steps": [MESSAGES["missing"]]}
    now = time.time()
    if p["status"] == "pending" and p["expires_at"] < now:
        _set_status(plan_id, "expired")
        p["status"] = "expired"
    if p["status"] != "pending":
        return _ended(p)
    taken = store.rows("UPDATE sheet_plans SET status='applying' WHERE plan_id=%s AND status='pending' "
                       "RETURNING plan_id", (plan_id,))
    if not taken:  # someone else (a double click) got here first
        return _ended(_plan(plan_id))

    sid, cells = p["spreadsheet_id"], p["cells"]
    ranges = [c["cell"] for c in cells]
    steps = ["Approved"]
    now_state = [_state(r) for r in (await io.get(sid, ranges))["ranges"]]
    if not all(_is(s, c["before_value"], c["before_formula"]) for s, c in zip(now_state, cells)):
        _set_status(plan_id, "stale")
        return {"status": "stale", "message": MESSAGES["stale"], "steps": steps + ["The sheet had changed; make a new card"]}
    steps.append("Checked again: sheet unchanged")

    try:
        await io.set(sid, [{"range": c["cell"], "values": [[c["after"]]]} for c in cells])
        failed = None
    except Exception as e:  # timeout or lost connection: find out what actually happened
        failed = e
    got = (await io.get(sid, ranges))["ranges"]
    after_state = [_state(r) for r in got]
    if failed is not None:
        done = [c for s, c in zip(after_state, cells) if _is(s, c["after"])]
        if not done:
            _set_status(plan_id, "stale")
            return {"status": "stale", "message": MESSAGES["stale"],
                    "steps": steps + [f"Google did not accept the write ({failed}); nothing changed"]}
        if len(done) < len(cells):
            changed = [c["cell"] for c in done]
            _save_log(_log_rows(p, done, user_email))
            receipt = {"status": "unknown", "message": MESSAGES["unknown"], "changed_cells": changed,
                       "steps": steps + [f"Only {len(done)} of {len(cells)} cells were written"]}
            _set_status(plan_id, "unknown", receipt)
            return receipt

    errors = [{"cell": c["cell"], "value": s[0]} for s, c in zip(after_state, cells) if s[0] in ERRORS]
    rows = _log_rows(p, cells, user_email)
    _save_log(rows)
    steps.append(f"Wrote {len(cells)} {'cell' if len(cells) == 1 else 'cells'}")
    steps.append("Read back: no errors" if not errors else
                 "Read back: " + ", ".join(f"{e['value']} in {e['cell']}" for e in errors))
    as_text = [c["cell"] for r, c in zip(got, cells)
               if ISO_DAY.fullmatch(c["after"]) and r.get("raw") and r["raw"][0] and isinstance(r["raw"][0][0], str)]
    if as_text:
        steps.append(f"Kept as text, not as a date: {', '.join(as_text)}. Set the format of these cells to Date in the sheet")
    receipt = {"status": "applied", "plan_id": plan_id, "spreadsheet": p["spreadsheet_name"], "written": len(cells),
               "errors": errors, **({"kept_as_text": as_text} if as_text else {}), "change_ids": [r[0] for r in rows], "steps": steps,
               "undo": "If this looks wrong, Undo it from the Drive changes page."}
    _set_status(plan_id, "applied", receipt)
    if source == "shared":
        _after_write(sid)
    return receipt


def _log_rows(p: dict, cells: list[dict], user_email: str, undo_of: str | None = None) -> list[tuple]:
    now = time.time()
    return [(f"{p['plan_id']}-{'u' if undo_of else 'c'}{i}", p["plan_id"], p["run_id"], user_email,
             p["spreadsheet_id"], p["tab"], c["cell"], c["before_value"], c["before_formula"], c["after"], now, undo_of)
            for i, c in enumerate(cells)]


# ---- undo -------------------------------------------------------------------

async def undo(plan_id: str, io: SheetIO, user_email: str) -> dict:
    refused = can_write(user_email)
    if refused:
        return {"status": "not_allowed", "message": refused, "steps": [refused]}
    p = _plan(plan_id)
    if not p:
        return {"status": "missing", "message": MESSAGES["missing"], "steps": [MESSAGES["missing"]]}
    done = store.rows("SELECT * FROM sheet_changes WHERE plan_id=%s AND undo_of IS NULL ORDER BY id", (plan_id,))
    if not done:
        return {"status": "not_applied", "message": "Nothing was written by this plan.", "steps": []}
    if any(r["undone_at"] for r in done):
        return {"status": "already_undone", "message": "This change has already been undone.", "steps": []}
    sid = p["spreadsheet_id"]
    ranges = [r["cell"] for r in done]
    state = [_state(r) for r in (await io.get(sid, ranges))["ranges"]]
    moved = [r["cell"] for s, r in zip(state, done) if not _is(s, r["after"])]
    if moved:
        msg = f"{', '.join(moved)} changed by someone later; not undone."
        return {"status": "stale", "message": msg, "steps": [msg]}
    await io.set(sid, [{"range": r["cell"], "values": [[r["before_formula"] or r["before_value"]]]} for r in done])
    now = time.time()
    store.execute("UPDATE sheet_changes SET undone_at=%s WHERE plan_id=%s AND undo_of IS NULL", (now, plan_id))
    back = [{"cell": r["cell"], "before_value": r["after"], "before_formula": "",
             "after": r["before_formula"] or r["before_value"]} for r in done]
    _save_log(_log_rows(p, back, user_email, undo_of=plan_id))
    _after_write(sid)
    return {"status": "applied", "undone": len(done), "steps": [f"Undone: {len(done)} cells restored"]}
