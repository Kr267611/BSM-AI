"""Changes to files in the signed-in person's own Google Drive: preview -> one approval card -> apply, with a log
and Undo. Same shape as sheet_edit.

The model never acts on a file directly. `preview` finds the real files, checks Google allows the change, saves a
plan with each file's state and returns the card. `apply` takes only the plan id: it checks who is asking, checks
no file changed since the card, does exactly the saved actions and logs each one so it can be undone.

Never: a permanent delete (files.delete) or any sharing / permission change. "Delete" means Trash.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid

import requests

from . import google_login, sheet_edit, store
from .errors import ToolInputError

log = logging.getLogger(__name__)

DRIVE = "https://www.googleapis.com/drive/v3"
DOCS = "https://docs.googleapis.com/v1"
SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"
FOLDER = "application/vnd.google-apps.folder"
GDOC = "application/vnd.google-apps.document"
GSHEET = "application/vnd.google-apps.spreadsheet"
TIMEOUT = 30
PLAN_TTL = 15 * 60
MAX_ACTIONS = 20
MAX_NAME = 200
MAX_FIND = 500
MAX_TEXT = 5000
FIELDS = ("id,name,mimeType,parents,trashed,modifiedTime,webViewLink,"
          "capabilities(canRename,canTrash,canUntrash,canEdit,canAddChildren)")
ACTIONS = ("rename", "move", "trash", "restore", "doc_replace", "doc_append")
DOC_ACTIONS = ("doc_replace", "doc_append")
LABELS = {"rename": "Rename", "move": "Move to folder", "trash": "Move to Trash", "restore": "Restore from Trash",
          "doc_replace": "Replace text in Doc", "doc_append": "Add to end of Doc"}
KIND = {FOLDER: "Folder", GDOC: "Doc", GSHEET: "Sheet", "application/pdf": "PDF"}
ID_LIKE = re.compile(r"^[A-Za-z0-9_-]{10,200}$")

NEED_GOOGLE = "Sign in with Google to change Drive files."
RELOGIN = "Changing Drive files needs a new permission: sign out once and sign in with Google again."
NO_RIGHTS = "Google refused: you do not have permission to do this on the file (it may belong to someone else)."
MESSAGES = {
    "stale": "The file changed after the card was made; nothing was changed. Make a new preview.",
    "expired": "This card is more than 15 minutes old; nothing was changed. Make a new preview.",
    "rejected": "The user cancelled this change. Do not run it again.",
    "missing": "Plan not found. Run mydrive_change_preview first.",
    "unknown": "The connection dropped midway; the outcome is unclear. Check the Drive changes page.",
}


class HttpError(Exception):
    def __init__(self, status: int, detail: str = ""):
        super().__init__(f"Google {status}: {detail}")
        self.status, self.detail = status, detail


# ---- Google -----------------------------------------------------------------

def _http(email: str, method: str, url: str, *, params=None, json=None, raw: bool = False):
    """One call to Google with this person's token. Tests replace this."""
    try:
        token = google_login.access_token(email)
    except google_login.GoogleError as e:
        raise ToolInputError(str(e))
    r = requests.request(method, url, params=params, json=json, timeout=TIMEOUT,
                         headers={"authorization": f"Bearer {token}"})
    if r.status_code == 401:
        raise ToolInputError(RELOGIN)
    if r.status_code >= 300:
        raise HttpError(r.status_code, r.text[:500])
    if raw:
        return r.text
    return r.json() if r.content else {}


def _explain(e: HttpError) -> str:
    detail = e.detail.lower()
    off = google_login.api_off_message(e.detail)
    if off:
        return off
    if "scope" in detail:
        return RELOGIN
    if e.status in (403, 404):
        return NO_RIGHTS
    if e.status == 429:
        return "Google is busy right now (too many requests). Please try again shortly."
    log.warning("Google error %s: %s", e.status, e.detail)
    return f"Google refused ({e.status}): {google_login.google_reason(e.detail)}"


def can_edit(email: str) -> str | None:
    """None when this person may change Drive files through the app, else the message to show."""
    if not email:
        return NEED_GOOGLE
    if not google_login.can_edit_drive(email):
        return RELOGIN
    return None


def _q(text: str) -> str:
    return text.replace("\\", "\\\\").replace("'", "\\'")


def _get_file(email: str, file_id: str) -> dict | None:
    try:
        return _http(email, "GET", f"{DRIVE}/files/{file_id}", params={"fields": FIELDS, "supportsAllDrives": "true"})
    except HttpError as e:
        if e.status in (400, 404):
            return None
        raise


def _list(email: str, q: str) -> list[dict]:
    return _http(email, "GET", f"{DRIVE}/files", params={
        "q": q, "fields": f"files({FIELDS})", "pageSize": 20, "supportsAllDrives": "true",
        "includeItemsFromAllDrives": "true"}).get("files", [])


def _as_id(ref: str) -> str | None:
    m = re.search(r"/d/([A-Za-z0-9_-]{10,})|[?&]id=([A-Za-z0-9_-]{10,})|/folders/([A-Za-z0-9_-]{10,})", ref)
    if m:
        return next(g for g in m.groups() if g)
    return ref if ID_LIKE.match(ref) else None


def _find(email: str, ref, *, folder: bool = False, trashed: bool = False) -> tuple[dict | None, list[str], str]:
    """(file, options, reason): the one file a name / id / link means, or why it can't be picked."""
    ref = str(ref or "").strip()
    if not ref:
        return None, [], "file_none"
    if folder and ref.lower() in ("root", "my drive", "mydrive"):
        root = _get_file(email, "root")
        if root:
            return root, [], ""
    fid = _as_id(ref)
    if fid:
        f = _get_file(email, fid)
        if f:
            return f, [], ""
    where = f" and trashed = {'true' if trashed else 'false'}" + (f" and mimeType = '{FOLDER}'" if folder else "")
    found = _list(email, f"name = '{_q(ref)}'{where}") or _list(email, f"name contains '{_q(ref)}'{where}")
    if len(found) == 1:
        return found[0], [], ""
    if found:
        return None, [f"{f['name']} (id: {f['id']})" for f in found], "file_ambiguous"
    return None, [], "folder_none" if folder else "file_none"


def _state(f: dict) -> dict:
    return {"name": f.get("name"), "parents": sorted(f.get("parents") or []), "trashed": bool(f.get("trashed"))}


def _folder_names(email: str, ids: list[str]) -> str:
    names = []
    for i in ids:
        f = _get_file(email, i)
        names.append("My Drive" if f and not f.get("parents") else (f or {}).get("name", i))
    return ", ".join(names) or "My Drive"


# ---- preview ----------------------------------------------------------------

def _need(reason: str, options: list[str], steps: list[str]) -> dict:
    return {"status": "needs_input", "reason": reason, "options": options, "steps": steps}


def _text(a: dict, key: str, limit: int) -> str | None:
    value = str(a.get(key) or "")
    return value if value.strip() and len(value) <= limit else None


def _action(email: str, a: dict) -> dict:
    """One checked action (with the file's state now), or {"need": (...)} saying why not."""
    kind = str(a.get("action") or "").strip()
    if kind not in ACTIONS:
        return {"need": ("action", list(ACTIONS),
                         f"'{kind}' is not supported. Files are never deleted for good; use 'trash' to remove one.")}
    f, options, reason = _find(email, a.get("file"), trashed=kind == "restore")
    if f is None:
        where = "in Trash" if kind == "restore" else "in Drive"
        return {"need": (reason, options, f"'{a.get('file') or ''}' not found {where}" if not options else
                         f"Several files are named '{a.get('file')}'; give the id")}
    caps = f.get("capabilities") or {}
    row = {"file_id": f["id"], "file": f["name"], "kind": KIND.get(f.get("mimeType"), "File"), "action": kind,
           "label": LABELS[kind], "link": f.get("webViewLink", ""), "state": _state(f)}
    no_rights = {"need": ("no_rights", [], f"'{f['name']}': {NO_RIGHTS}")}

    if kind == "rename":
        new = (_text(a, "new_name", MAX_NAME) or "").strip()
        if not new or new == f["name"]:
            return {"need": ("new_name", [], f"Give a new name for '{f['name']}' (1-{MAX_NAME} characters)")}
        if not caps.get("canRename", True):
            return no_rights
        return {**row, "before": f["name"], "after": new}
    if kind == "move":
        to, options, reason = _find(email, a.get("folder"), folder=True)
        if to is None:
            return {"need": (reason, options, f"Folder '{a.get('folder') or ''}' not found" if not options else
                             "Several folders have this name; give the id")}
        if to.get("mimeType", FOLDER) != FOLDER:
            return {"need": ("folder_none", [], f"'{to['name']}' is not a folder")}
        parents = f.get("parents") or []
        if to["id"] in parents:
            return {"need": ("same_folder", [], f"'{f['name']}' is already in '{to['name']}'")}
        if not (to.get("capabilities") or {}).get("canAddChildren", True):
            return no_rights
        return {**row, "before": _folder_names(email, parents), "after": to["name"], "to_folder": to["id"],
                "from_parents": parents}
    if kind == "trash":
        if f.get("trashed"):
            return {"need": ("already", [], f"'{f['name']}' is already in Trash")}
        if not caps.get("canTrash", True):
            return no_rights
        return {**row, "before": "In Drive", "after": "Trash (can be restored for 30 days)"}
    if kind == "restore":
        if not caps.get("canUntrash", True):
            return no_rights
        return {**row, "before": "Trash", "after": "Drive mein wapas"}

    # Google Docs: text only, tied to the Doc's revision when the card was made
    if f.get("mimeType") != GDOC:
        return {"need": ("not_a_doc", [], f"'{f['name']}' is not a Google Doc; its content cannot be changed")}
    if not caps.get("canEdit", True):
        return no_rights
    revision = _http(email, "GET", f"{DOCS}/documents/{f['id']}", params={"fields": "revisionId"})["revisionId"]
    if kind == "doc_append":
        text = _text(a, "text", MAX_TEXT)
        if text is None:
            return {"need": ("text", [], f"Jodne wala text do (1-{MAX_TEXT} akshar)")}
        return {**row, "before": "(Doc ka end)", "after": text, "revision": revision}
    find, replace = _text(a, "find", MAX_FIND), str(a.get("replace") or "")
    if find is None or len(replace) > MAX_TEXT:
        return {"need": ("text", [], "Give both the text to find and the text to write")}
    body = _http(email, "GET", f"{DRIVE}/files/{f['id']}/export", params={"mimeType": "text/plain"}, raw=True)
    count = body.count(find)
    if not count:
        return {"need": ("text_not_found", [], f"'{find}' not found in '{f['name']}'")}
    return {**row, "before": find, "after": replace, "count": count, "revision": revision}


def public(row: dict) -> dict:
    return {k: row.get(k) for k in ("file_id", "file", "kind", "action", "label", "before", "after", "count", "link")}


def preview(args: dict, email: str) -> dict:
    refused = can_edit(email)
    if refused:
        return {"status": "not_allowed", "message": refused, "steps": [refused]}
    actions = args.get("actions")
    if not isinstance(actions, list) or not actions:
        return _need("actions_none", [], ["No actions given"])
    if len(actions) > MAX_ACTIONS:
        return _need("too_many", [], [f"At most {MAX_ACTIONS} actions per card; split the work"])
    rows, steps = [], []
    try:
        for a in actions:
            row = _action(email, a if isinstance(a, dict) else {})
            if "need" in row:
                reason, options, step = row["need"]
                return _need(reason, options, steps + [step])
            if any(r["file_id"] == row["file_id"] for r in rows):
                return _need("same_file_twice", [], steps + [f"'{row['file']}' pe ek card mein ek hi kaam"])
            rows.append(row)
            steps.append(f"{row['label']}: {row['file']}")
    except HttpError as e:
        return {"status": "failed", "message": _explain(e), "steps": steps + [_explain(e)]}

    plan_id = uuid.uuid4().hex[:12]
    run = sheet_edit.RUN.get() or {}
    now = time.time()
    store.execute("INSERT INTO drive_plans (plan_id, run_id, user_email, actions, status, created_at, expires_at, "
                  "receipt) VALUES (%s,%s,%s,%s,'pending',%s,%s,NULL)",
                  (plan_id, run.get("run_id", ""), email, json.dumps(rows, ensure_ascii=False), now, now + PLAN_TTL))
    return {"status": "ready", "plan_id": plan_id, "actions": [public(r) for r in rows], "count": len(rows),
            "steps": steps + [f"Card ready: {len(rows)} actions"],
            "next": "Now pass this plan_id to mydrive_change_apply; the user approves it on the card."}


def _plan(plan_id: str, email: str | None) -> dict | None:
    """A plan of this person (email=None: anyone's, for admins)."""
    found = store.rows("SELECT * FROM drive_plans WHERE plan_id=%s" + ("" if email is None else " AND user_email=%s"),
                       (plan_id,) if email is None else (plan_id, email))
    if not found:
        return None
    p = found[0]
    p["actions"] = json.loads(p["actions"])
    p["receipt"] = json.loads(p["receipt"]) if p.get("receipt") else None
    return p


def card(plan_id: str, email: str) -> dict | None:
    """The approval card, only for the person whose plan it is."""
    p = _plan(plan_id, email)
    if not p:
        return None
    return {"kind": "drive", "plan_id": plan_id, "count": len(p["actions"]), "actions": [public(r) for r in p["actions"]]}


def without_trash(plan_id: str, email: str) -> bool:
    """May this plan run without a card in Auto? Not when it moves anything to Trash (or the plan is not theirs)."""
    p = _plan(plan_id, email)
    return bool(p) and not any(a.get("action") == "trash" for a in p["actions"])


def reject(plan_id: str) -> None:
    store.execute("UPDATE drive_plans SET status='rejected' WHERE plan_id=%s AND status='pending'", (plan_id,))


# ---- apply ------------------------------------------------------------------

def _set_status(plan_id: str, status: str, receipt: dict | None = None) -> None:
    store.execute("UPDATE drive_plans SET status=%s, receipt=COALESCE(%s, receipt) WHERE plan_id=%s",
                  (status, json.dumps(receipt, ensure_ascii=False) if receipt else None, plan_id))


def _ended(p: dict) -> dict:
    if p["receipt"]:
        return p["receipt"]
    status = "unknown" if p["status"] == "applying" else p["status"]
    return {"status": status, "message": MESSAGES.get(status, status), "steps": [MESSAGES.get(status, status)]}


def _reached(f: dict | None, row: dict, undo: bool = False) -> bool:
    """Is the file now in the state this action (or its undo) leaves it in?"""
    if f is None:
        return False
    kind, parents = row["action"], set(f.get("parents") or [])
    if kind == "rename":
        return f.get("name") == (row["before"] if undo else row["after"])
    if kind == "move":
        to, back = {row["to_folder"]}, set(row["from_parents"])
        return (back <= parents and not to & parents) if undo else (to <= parents and not back & parents)
    if kind in ("trash", "restore"):
        return bool(f.get("trashed")) == ((kind == "trash") != undo)
    return False


def _do(email: str, row: dict, undo: bool = False) -> dict:
    fid, kind = row["file_id"], row["action"]
    params = {"supportsAllDrives": "true", "fields": FIELDS}
    if kind == "rename":
        return _http(email, "PATCH", f"{DRIVE}/files/{fid}", params=params,
                     json={"name": row["before"] if undo else row["after"]})
    if kind == "move":
        add, drop = (",".join(row["from_parents"]), row["to_folder"]) if undo else \
            (row["to_folder"], ",".join(row["from_parents"]))
        return _http(email, "PATCH", f"{DRIVE}/files/{fid}", params={**params, "addParents": add,
                                                                       "removeParents": drop}, json={})
    if kind in ("trash", "restore"):
        return _http(email, "PATCH", f"{DRIVE}/files/{fid}", params=params,
                     json={"trashed": (kind == "trash") != undo})
    request = ({"replaceAllText": {"containsText": {"text": row["before"], "matchCase": True},
                                   "replaceText": row["after"]}} if kind == "doc_replace" else
               {"insertText": {"endOfSegmentLocation": {"segmentId": ""}, "text": "\n" + row["after"]}})
    out = _http(email, "POST", f"{DOCS}/documents/{fid}:batchUpdate",
                json={"requests": [request], "writeControl": {"requiredRevisionId": row["revision"]}})
    changed = ((out.get("replies") or [{}])[0].get("replaceAllText") or {}).get("occurrencesChanged")
    return {"occurrences": changed}


def _log(plan_id: str, email: str, i: int, row: dict, result: dict) -> None:
    """Google already changed the file: retry only the log, never the change."""
    detail = json.dumps({**row, "result": result}, ensure_ascii=False)
    for attempt in range(3):
        try:
            store.execute("INSERT INTO drive_changes (id, plan_id, user_email, file_id, file_name, action, detail, at, "
                          "undone_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,NULL) ON CONFLICT (id) DO NOTHING",
                          (f"{plan_id}-{i}", plan_id, email, row["file_id"], row["file"], row["action"], detail,
                           time.time()))
            return
        except Exception as e:
            log.warning("drive_changes save failed (try %s): %s", attempt + 1, e)
    log.error("drive_changes could not be saved for plan %s", plan_id)


def apply(args: dict, email: str) -> dict:
    plan_id = str(args.get("plan_id") or "")
    refused = can_edit(email)
    if refused:
        return {"status": "not_allowed", "message": refused, "steps": [refused]}
    p = _plan(plan_id, email)
    if not p:
        return {"status": "missing", "message": MESSAGES["missing"], "steps": [MESSAGES["missing"]]}
    if p["status"] == "pending" and p["expires_at"] < time.time():
        _set_status(plan_id, "expired")
        p["status"] = "expired"
    if p["status"] != "pending":
        return _ended(p)
    if not store.rows("UPDATE drive_plans SET status='applying' WHERE plan_id=%s AND status='pending' "
                      "RETURNING plan_id", (plan_id,)):
        return _ended(_plan(plan_id, email))  # a double click got here first

    rows, steps = p["actions"], ["Approved"]

    def finish(status: str, message: str, done: int, more: list[str]) -> dict:
        receipt = {"status": status, "message": message, "plan_id": plan_id, "done": done, "steps": steps + more,
                   "undo": "If this looks wrong, Undo it from the Drive changes page." if done else ""}
        _set_status(plan_id, status, receipt)
        return receipt

    try:
        for row in rows:
            if row["action"] not in DOC_ACTIONS and _state(_get_file(email, row["file_id"]) or {}) != row["state"]:
                return finish("stale", MESSAGES["stale"], 0, [f"'{row['file']}' changed after the card was made"])
    except HttpError as e:
        return finish("failed", _explain(e), 0, [_explain(e)])
    steps.append("Checked again: files unchanged")

    done = 0
    for i, row in enumerate(rows):
        try:
            result = _do(email, row)
        except HttpError as e:
            stale = row["action"] in DOC_ACTIONS and e.status == 400 and "revision" in e.detail.lower()
            msg = MESSAGES["stale"] if stale else _explain(e)
            if not done:
                return finish("stale" if stale else "failed", msg, 0, [f"'{row['file']}': {msg}"])
            return finish("partial", f"{done} of {len(rows)} actions done, then stopped: {msg}", done,
                          [f"'{row['file']}': {msg}"])
        except (requests.RequestException, ToolInputError) as e:
            if row["action"] in DOC_ACTIONS or not _reached(_get_file(email, row["file_id"]), row):
                status = "unknown" if row["action"] in DOC_ACTIONS else ("failed" if not done else "partial")
                return finish(status, MESSAGES["unknown"] if status == "unknown" else str(e), done,
                              [f"'{row['file']}': {e}"])
            result = {}
        _log(plan_id, email, i, row, result)
        done += 1
        n = result.get("occurrences")
        steps.append(f"{row['label']}: {row['file']}" + (f" ({n} places)" if n is not None else ""))
    return finish("applied", f"{done} kaam ho gaye", done, [])


# ---- undo -------------------------------------------------------------------

def undo(plan_id: str, email: str, any_user: bool = False) -> dict:
    p = _plan(plan_id, None if any_user else email)
    if not p:
        return {"status": "missing", "message": "Change not found.", "steps": []}
    owner = p["user_email"]
    done = store.rows("SELECT * FROM drive_changes WHERE plan_id=%s ORDER BY id DESC", (plan_id,))
    if not done:
        return {"status": "not_applied", "message": "Nothing was changed by this plan.", "steps": []}
    if any(r["undone_at"] for r in done):
        return {"status": "already_undone", "message": "This change has already been undone.", "steps": []}
    docs = [r for r in done if r["action"] in DOC_ACTIONS]
    files = [r for r in done if r["action"] not in DOC_ACTIONS]
    doc_note = [f"Restore the text of '{r['file_name']}' (Doc) from File > Version history in Google Docs"
                for r in docs]
    if not files:
        return {"status": "not_undoable", "message": "; ".join(doc_note), "steps": doc_note,
                "links": [json.loads(r["detail"]).get("link") for r in docs]}
    undone, skipped = [], []
    for r in files:
        row = json.loads(r["detail"])
        if not _reached(_get_file(owner, row["file_id"]), row):
            skipped.append(f"'{row['file']}' was changed by someone later; not undone")
            continue
        try:
            _do(owner, row, undo=True)
        except HttpError as e:
            skipped.append(f"'{row['file']}': {_explain(e)}")
            continue
        store.execute("UPDATE drive_changes SET undone_at=%s WHERE id=%s", (time.time(), r["id"]))
        undone.append(f"Reverted: {row['label']} ({row['file']})")
    if not undone:
        return {"status": "stale", "message": "; ".join(skipped), "steps": skipped + doc_note}
    return {"status": "applied", "undone": len(undone), "steps": undone + skipped + doc_note}


# ---- the person's own Google Sheets, for sheet_edit -------------------------

def _fmt(v) -> str:
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return "" if v is None else str(v)


class UserSheetIO:
    """sheet_edit's SheetIO over the Sheets API with this person's own token (their own Drive)."""

    def __init__(self, email: str):
        self.email = email

    def _call(self, method: str, url: str, **kw):
        return _http(self.email, method, url, **kw)

    async def find(self, name_or_id: str) -> list[dict]:
        def run():
            fid = _as_id(name_or_id.strip())
            if fid:
                try:
                    meta = self._call("GET", f"{SHEETS}/{fid}", params={"fields": "properties.title"})
                    return [{"id": fid, "name": meta["properties"]["title"]}]
                except HttpError:
                    pass
            q = f"mimeType = '{GSHEET}' and trashed = false and name contains '{_q(name_or_id.strip())}'"
            out = self._call("GET", f"{DRIVE}/files", params={"q": q, "fields": "files(id,name)", "pageSize": 50,
                                                              "supportsAllDrives": "true",
                                                              "includeItemsFromAllDrives": "true"})
            return [{"id": f["id"], "name": f["name"]} for f in out.get("files", [])]
        return await asyncio.to_thread(run)

    async def tabs(self, sid: str) -> list[dict]:
        out = await asyncio.to_thread(self._call, "GET", f"{SHEETS}/{sid}", params={"fields": "sheets.properties.title"})
        return [{"tab": s["properties"]["title"]} for s in out.get("sheets", [])]

    async def get(self, sid: str, ranges: list[str]) -> dict:
        def grid(render: str) -> list[list]:
            params = [("ranges", r) for r in ranges] + [
                ("majorDimension", "ROWS"), ("valueRenderOption", render),
                ("dateTimeRenderOption", "FORMATTED_STRING" if render == "FORMATTED_VALUE" else "SERIAL_NUMBER")]
            out = self._call("GET", f"{SHEETS}/{sid}/values:batchGet", params=params)
            return [vr.get("values", []) for vr in out.get("valueRanges", [])]
        vals, forms, raws = await asyncio.gather(*(asyncio.to_thread(grid, r) for r in
                                                   ("FORMATTED_VALUE", "FORMULA", "UNFORMATTED_VALUE")))
        return {"ranges": [{"range": r, "values": [[_fmt(c) for c in row] for row in v],
                            "formulas": [[_fmt(c) for c in row] for row in f], "raw": w}
                           for r, v, f, w in zip(ranges, vals, forms, raws)]}

    async def set(self, sid: str, data: list[dict]) -> dict:
        out = await asyncio.to_thread(self._call, "POST", f"{SHEETS}/{sid}/values:batchUpdate", json={
            "valueInputOption": "USER_ENTERED",
            "data": [{"range": d["range"], "majorDimension": "ROWS", "values": d["values"]} for d in data]})
        return {"updated_cells": out.get("totalUpdatedCells", 0)}
