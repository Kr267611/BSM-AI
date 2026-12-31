"""HTTP API for the web app (and later WhatsApp webhook + scheduler)."""

import json
import logging
import re
import time
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime
from typing import Literal
from urllib.parse import quote
from zoneinfo import ZoneInfo

import asyncio

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, Response, StreamingResponse
import psycopg
from pydantic import BaseModel, Field

from . import access, access_rules, attached_sheets, auth, catalog, chat_files, chrome_link, db, departments, drive_edit, drive_sync, evals, fms_answers, fms_dashboard, fms_doers, fms_employees, fms_import, fms_people, fms_remind, fms_report, fms_shelf, google_login, gsheets, langfuse, mcp_hub, office_pc, orchestrator, pc_link, personal_memory, rag, seed, sheet_edit, store, tools, tracing, voice
from .errors import ToolInputError
from .llm.base import LLMError
from .llm.registry import get_provider
from .config import APP_TZ, COMPANY_NAME, CORS_ORIGINS, MONTHLY_BUDGET_INR, TOTAL_BUDGET_INR, USD_INR, has_key


log = logging.getLogger("bsm")
if not log.handlers:  # uvicorn only sets up its own loggers; without this, BSM AI's info lines never reach the Render log
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s: %(message)s"))
    log.addHandler(_handler)
    log.setLevel(logging.INFO)


def _embed_docs() -> None:
    try:
        n = rag.embed_missing()
        if n:
            log.info("Embedded %d document chunks", n)
    except Exception as e:  # search still works keyword-only
        log.warning("Document embeddings skip: %s", e)


@asynccontextmanager
async def lifespan(_: FastAPI):
    seed.build()
    store.init()
    access.init()
    personal_memory.init()
    departments.init()
    office_pc.init()
    pc_link.init()
    chrome_link.init()
    tracing.init()
    evals.init()
    evals.mark_stale()
    rag.init()
    db.setup_sql_logins()
    departments.refresh_grants()
    embed_task = asyncio.create_task(asyncio.to_thread(_embed_docs))
    await mcp_hub.start()
    sync_task = asyncio.create_task(drive_sync.loop())
    yield
    sync_task.cancel()
    embed_task.cancel()
    await mcp_hub.stop()
    db.close()


app = FastAPI(title="BSM AI Business Agent", lifespan=lifespan)


@app.middleware("http")
async def require_login(request: Request, call_next):
    path, token = request.scope["path"], auth.bearer(request.headers.get("authorization"))
    if auth.is_open(path, request.method):
        return await call_next(request)
    person = await asyncio.to_thread(access.for_token, token)
    if person is None:
        return JSONResponse({"detail": "Please sign in"}, status_code=401)
    if not access_rules.allowed(person, access_rules.need_for(request.method, path)):
        return JSONResponse({"detail": access.NO_ACCESS, "code": "no_access"}, status_code=403)
    request.state.person = person
    access.CURRENT.set(person)
    fresh = auth.renewed_token(token)
    response = await call_next(request)
    if fresh and response.status_code != 401:
        response.headers[auth.TOKEN_HEADER] = fresh  # keeps an active login going (see auth.TOKEN_DAYS)
    return response


BACKGROUND: set[asyncio.Task] = set()  # keeps a started background task from being garbage-collected


def _in_background(work) -> None:
    """Start work that goes on after the answer; a failure is logged."""
    def done(task: asyncio.Task) -> None:
        BACKGROUND.discard(task)
        if not task.cancelled() and task.exception():
            log.warning("Background work failed", exc_info=task.exception())
    task = asyncio.create_task(work)
    BACKGROUND.add(task)
    task.add_done_callback(done)


def _person(request: Request) -> access.Person:
    return request.state.person


def _user(request: Request) -> str:
    """The caller's email ("" = the shared setup password, or no login set up)."""
    return _person(request).email


# Limits inside a module; whether the module itself is allowed is in access_rules.py.

def _only(request: Request) -> set[str] | None:
    """The departments this person sees; None = all of them."""
    p = _person(request)
    return None if p.all_departments else set(p.departments)


def _department_access(request: Request, dept_id: str) -> None:
    if not _person(request).sees(dept_id):
        raise HTTPException(404, "Department not found")


def _system_access(request: Request, sid: str) -> None:
    if not _person(request).all_departments and not _person(request).sees(departments.department_of(sid)):
        raise HTTPException(404, "System not found")


def _all_departments(request: Request) -> None:
    if not _person(request).all_departments:
        raise HTTPException(403, "This needs FMS access to all departments. Ask your admin.")


def _sheet_access(request: Request, spreadsheet_id: str) -> None:
    """A sheet of a department you don't see can't be read here, nor added to your own department to open it that way."""
    if departments.sheet_closed_to(_person(request), spreadsheet_id.strip()):
        raise HTTPException(403, "This sheet belongs to an FMS department you don't have access to. Ask your admin.")


def _skill_allowed(p: access.Person, sid: str, level: str = access.VIEW) -> bool:
    """A system's own skill follows FMS and its department; every other skill follows the Skills module."""
    if sid.startswith(departments.SKILL_PREFIX):
        return p.can("fms", level) and (p.all_departments or p.sees(departments.department_of(sid.removeprefix(departments.SKILL_PREFIX))))
    return p.can("skills", level)


def _skill_edit(request: Request, sid: str) -> None:
    if not _skill_allowed(_person(request), sid, access.EDIT):
        raise HTTPException(404, "Skill not found")


def _sees_report(p: access.Person, a: dict) -> bool:
    """Saved reports are shared, but only with people who may see the data in them."""
    return p.admin or (access.can_run_sql(p, a["sql"]) if (a["sql"] or "").strip() else bool(p.email) and a["created_by"] == p.email)


# Added last so it wraps the login check: 401 replies still carry CORS headers.
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"],
                   expose_headers=[auth.TOKEN_HEADER])


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


# ---- health / overview ----------------------------------------------------

@app.get("/api/health")
def health():
    live = [m for m in catalog.all_models() if m["has_key"] and m["provider"] != "demo"]
    return {"ok": True, "company": COMPANY_NAME, "demo_mode": not live, "auth_required": auth.enabled(),
            "database": "postgres", "sql_guard": db.sql_guard}


class LoginIn(BaseModel):
    password: str


@app.post("/api/login")
async def login(body: LoginIn):
    if not auth.enabled():
        return {"token": "", "expires": 0}
    if not auth.shared_login_allowed() or not auth.check_password(body.password):
        await asyncio.sleep(1)
        raise HTTPException(401, "Wrong password")
    token, exp = auth.make_token()
    return {"token": token, "expires": exp}


# ---- Sign in with Google --------------------------------------------------------

@app.get("/api/auth/config")
def auth_config():
    return {"password": auth.shared_login_allowed(), "google": auth.google_enabled(),
            # Not secret: lets anyone check why logins end early (an unset APP_SECRET resets them on restart).
            "login_days": auth.TOKEN_DAYS, "login_survives_restart": auth.SECRET_SET}


def _api_base(request: Request) -> str:
    proto = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}"


def _back_to_web(fragment: dict) -> RedirectResponse:
    from urllib.parse import urlencode
    res = RedirectResponse(f"{google_login.web_url()}/login#{urlencode(fragment)}", status_code=302)
    res.delete_cookie(google_login.STATE_COOKIE, path="/api/auth/google")
    return res


@app.get("/api/auth/google/start")
def google_start(request: Request, next: str = "/", consent: int = 0):
    if not auth.google_enabled():
        return _back_to_web({"error": "Google sign-in is not set up on the server yet."})
    state, nonce = google_login.make_state(next, bool(consent))
    res = RedirectResponse(google_login.auth_url(_api_base(request), state, bool(consent)), status_code=302)
    res.set_cookie(google_login.STATE_COOKIE, nonce, max_age=google_login.STATE_MAX_AGE, httponly=True,
                   secure=request.url.scheme == "https" or _api_base(request).startswith("https"),
                   samesite="lax", path="/api/auth/google")
    return res


@app.get("/api/auth/google/callback")
async def google_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    answer, email = await asyncio.to_thread(_google_answer, request, code, state, error)
    if email:
        _in_background(departments.login_back(email))  # FMS sheets that waited for this person's login
    return answer


def _google_answer(request: Request, code: str, state: str, error: str) -> tuple[RedirectResponse, str]:
    """Where to send the browser after Google's page, and who has signed in ("" when nobody has)."""
    if error:
        return _back_to_web({"error": "Google sign-in was cancelled." if error == "access_denied" else f"Google said: {error}"}), ""
    try:
        data = google_login.read_state(state, request.cookies.get(google_login.STATE_COOKIE, ""))
        user = google_login.finish(code, _api_base(request))
    except google_login.GoogleError as e:
        return _back_to_web({"error": str(e)}), ""
    except Exception:
        log.exception("Google sign-in failed")
        return _back_to_web({"error": "Google sign-in failed. Please try again."}), ""
    if user.get("needs_consent") and not data.get("c"):
        # Google gave no lasting Drive access this time: ask once more with the consent screen.
        state2, nonce = google_login.make_state(data.get("next", "/"), True)
        res = RedirectResponse(google_login.auth_url(_api_base(request), state2, True), status_code=302)
        res.set_cookie(google_login.STATE_COOKIE, nonce, max_age=google_login.STATE_MAX_AGE, httponly=True,
                       secure=_api_base(request).startswith("https"), samesite="lax", path="/api/auth/google")
        return res, ""
    token, exp = auth.make_token(user["email"])
    return _back_to_web({"token": token, "name": user.get("name") or user["email"].split("@")[0],
                         "email": user["email"], "next": data.get("next", "/")}), user["email"]


@app.get("/api/me")
def me(request: Request):
    p = _person(request)
    u = google_login.get_user(p.email) if p.email else None
    return {"email": p.email, "name": access.name_of(p.email) if p.email else "", "picture": (u or {}).get("picture", ""),
            "drive": bool(p.email) and google_login.drive_connected(p.email), "admin": p.admin, "modules": p.modules,
            "departments": list(p.departments), "my_score": fms_doers.is_linked(p.email)}


# ---- the Access page (admins only, see access_rules.py) -------------------------

MODULE_LABELS = {
    "chat": "Chat", "company_data": "Company data in chat", "fms": "FMS", "connectors": "Connectors", "skills": "Skills",
    "bots": "Bots", "drive_changes": "Drive changes", "saved_reports": "Saved reports", "reports": "Reports & alerts",
    "memory": "Memory", "models": "Models & routing", "usage": "Usage & budget", "logs": "Run logs & evals",
    "chrome": "Chrome control", "computer": "Computer control", "phone": "Phone control",
    "auto_mode": "Auto mode in chat"}


class PersonIn(BaseModel):
    email: str
    name: str
    modules: dict[str, str] = {}
    departments: list[str] = []


class PersonPatch(BaseModel):
    name: str | None = None
    modules: dict[str, str] | None = None
    departments: list[str] | None = None
    active: bool | None = None


def _access_call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except access.AccessError as e:
        raise HTTPException(e.status, e.message) from e


@app.get("/api/access")
def access_list():
    return {"modules": [{"key": k, "label": MODULE_LABELS[k], "levels": list(lv)} for k, lv in access.MODULES.items()],
            "departments": [{"id": d["id"], "name": d["name"]} for d in departments.list_departments()],
            "people": access.people()}


@app.post("/api/access")
def access_add(body: PersonIn, request: Request):
    return _access_call(access.create, body.email, body.name, body.modules, body.departments, _user(request))


@app.patch("/api/access/{email}")
def access_change(email: str, body: PersonPatch, request: Request):
    return _access_call(access.update, email, name=body.name, modules=body.modules, departments=body.departments,
                        active=body.active, by=_user(request))


@app.post("/api/auth/google/disconnect")
def google_disconnect(request: Request):
    email = _user(request)
    if email:
        google_login.disconnect(email)
    return {"ok": True}


# ---- chat -----------------------------------------------------------------

class SheetRef(BaseModel):
    id: str
    name: str = ""
    source: str = "shared"  # mine = the person's own Drive, shared = the BSM AI folder


class TabIn(BaseModel):  # the tab open beside the Chrome side panel
    id: int
    url: str
    title: str = ""


class ChatIn(BaseModel):
    message: str
    files: list[str] = []  # ids from POST /api/chat-files; with files the message may be empty
    sheets: list[SheetRef] | None = None  # None = keep the chat's attached sheets; [] = remove them
    conversation_id: str | None = None
    model: str = "auto"
    bot: str | None = None
    user_name: str | None = None
    tab: TabIn | None = None
    # Auto: writes whose tool allows it run without a card, if the person has auto_mode (checked before every call).
    permission: Literal["ask", "auto"] = "ask"
    voice: bool = False  # asked in voice mode: the answer starts with a few sentences made to be read aloud


@app.post("/api/chat")
async def chat(body: ChatIn, request: Request):
    text = body.message.strip()
    if not text and not body.files:
        raise HTTPException(400, "Message is empty")
    person = _person(request)
    email = person.email
    try:
        files = chat_files.find(body.files, email, body.conversation_id)
    except chat_files.FileError as e:
        raise HTTPException(e.status, e.message)
    title = text or files[0]["name"]
    conv_id, bot_id = store.ensure_conversation(body.conversation_id, title, body.bot, email)
    user_name = orchestrator.clean_name((access.name_of(email) if email else "") or body.user_name)
    store.add_message(conv_id, "user", text, {"files": chat_files.bind(files, conv_id)} if files else None)
    if body.sheets is not None:
        attached_sheets.save(conv_id, attached_sheets.clean([s.model_dump() for s in body.sheets]))
    sheets = attached_sheets.load(conv_id)

    async def events():
        steps: list[dict] = []
        answer, done, mid = "", {}, ""
        draft = ""  # the answer being written: saved only if the person stops it
        trace = tracing.Trace("chat", conv_id, email, bot_id, title)
        trace.has_files = bool(chat_files.of_chat(conv_id))
        yield _sse({"type": "conversation", "conversation_id": conv_id, "bot": bot_id})
        try:
            async for ev in orchestrator.run(conv_id, text, body.model, bot_id, user_name, email, sheets=sheets,
                                            tab=body.tab.model_dump() if body.tab else None, person=person,
                                            auto=body.permission == "auto", voice=body.voice, files=files):
                if ev["type"] == "answer_delta":
                    draft += ev["text"]
                    yield _sse(ev)
                    continue
                trace.see(ev)
                if ev["type"] in ("route", "step_start") or (ev["type"] == "llm" and ev.get("text")):
                    # another model starts over, or the words belong to a tool step
                    draft = ""
                if ev["type"] == "answer":
                    answer = ev["text"]
                elif ev["type"] == "done":
                    done = ev
                elif ev["type"] == "error":
                    answer = ev["message"]
                elif ev["type"] == "screen":  # live view only: screenshots are not saved with the message
                    steps.append({k: v for k, v in ev.items() if k != "image"})
                else:
                    steps.append(ev)
                if ev["type"] == "file":  # remember whose chat made it, so only they can download it
                    store.execute("INSERT INTO files VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (file_id) DO NOTHING",
                                  (ev["file_id"], conv_id, ev.get("step"), ev["name"], ev["mime"], time.time()))
                if ev["type"] == "done":
                    mid = store.add_message(conv_id, "assistant", answer, {"steps": steps, "summary": done})
                    ev = {**ev, "message_id": mid}
                yield _sse(ev)
        except Exception as e:  # never just drop the connection: say what happened and keep a record
            trace.crash(e)
            answer = f"Something went wrong on the server, so the answer is incomplete. Please try again. (ref: {trace.id})"
            yield _sse({"type": "error", "message": answer})
        finally:
            if answer and not done:
                mid = store.add_message(conv_id, "assistant", answer, {"steps": steps, "error": True})
            elif draft and not done:  # Stop, or the page was closed: keep what was written
                mid = store.add_message(conv_id, "assistant", draft, {"steps": steps, "stopped": True})
            trace.finish(mid)

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _sse(ev: dict) -> str:
    return f"data: {json.dumps(ev, default=str, ensure_ascii=False)}\n\n"


@app.post("/api/chat-files")
async def add_chat_file(request: Request):
    """A photo, PDF or Excel file for the next question: form fields `file` and, for a photo, `thumb` (a small picture)."""
    size = request.headers.get("content-length", "")
    if not size.isdigit():
        raise HTTPException(411, "The size of the file is missing.")
    if int(size) > chat_files.MAX_BYTES + 100_000:  # refused before it is read; the rest is the form around the file
        raise HTTPException(413, "This file is over 10 MB. Add a smaller one.")
    async with request.form(max_files=1, max_fields=2, max_part_size=chat_files.MAX_THUMB + 1000) as form:
        file = form.get("file")
        if file is None or isinstance(file, str):
            raise HTTPException(400, "No file received.")
        data, name, thumb = await file.read(), file.filename or "", str(form.get("thumb") or "")
    try:
        return await chat_files.add(_user(request), data, name, thumb)
    except chat_files.FileError as e:
        raise HTTPException(e.status, e.message)


@app.delete("/api/chat-files/{file_id}")
def remove_chat_file(file_id: str, request: Request, background: BackgroundTasks):
    """Takes a file off before it is sent; a sent one goes with its chat."""
    gone = chat_files.drop_unsent(file_id, _user(request))
    if not gone:
        raise HTTPException(404, "File not found")
    background.add_task(chat_files.erase, gone)
    return {"ok": True}


@app.post("/api/voice/transcribe")
async def transcribe_voice(request: Request):
    """Body is the raw recording from the 🎤 button; returns the spoken words as text."""
    try:
        audio = await voice.read_upload(request.stream(), request.headers.get("content-length"))
        text = await voice.transcribe(audio, request.headers.get("content-type", ""))
    except voice.VoiceError as e:
        raise HTTPException(e.status, e.message)
    return {"text": text}


class SpeakIn(BaseModel):
    text: str


@app.get("/api/voice/config")
def voice_config():
    return voice.config()


@app.post("/api/voice/speak")
async def speak_voice(body: SpeakIn):
    """The answer read aloud (mp3) in the Fish Audio or ElevenLabs voice, for voice mode."""
    try:
        audio = await voice.speak(body.text)
    except voice.VoiceError as e:
        raise HTTPException(e.status, e.message)
    return Response(content=audio, media_type="audio/mpeg")


class ApprovalIn(BaseModel):
    decision: str  # approve | reject
    input: dict | None = None


@app.post("/api/approvals/{approval_id}")
def approve(approval_id: str, body: ApprovalIn, request: Request):
    if body.decision not in {"approve", "reject"}:
        raise HTTPException(400, "decision must be 'approve' or 'reject'")
    if not orchestrator.resolve_approval(approval_id, body.decision, body.input, by=_user(request)):
        raise HTTPException(404, "This approval is no longer pending")
    return {"ok": True}


@app.get("/api/conversations")
def conversations(request: Request):
    return store.rows("SELECT * FROM conversations WHERE user_email=%s ORDER BY updated_at DESC LIMIT 50",
                      (_user(request),))


def _own(request: Request, conv_id: str) -> None:
    if not store.owns_conversation(conv_id, _user(request)):
        raise HTTPException(404, "Chat not found")


@app.get("/api/sheet-changes")
def sheet_changes(request: Request):
    """Sheet edits made through the agent: your own, or everyone's for admins. Newest first."""
    user = _user(request)
    who = "" if _person(request).admin else "AND c.user_email=%s"
    rows = store.rows(
        "SELECT c.id, c.plan_id, c.user_email, c.spreadsheet_id, p.spreadsheet_name, c.tab, c.cell, c.before_value, "
        "c.before_formula, c.after, c.at, c.undone_at, c.undo_of FROM sheet_changes c "
        f"LEFT JOIN sheet_plans p ON p.plan_id = c.plan_id WHERE 1=1 {who} ORDER BY c.at DESC, c.id LIMIT 200",
        () if not who else (user,))
    return rows


@app.post("/api/sheet-changes/{plan_id}/undo")
async def undo_sheet_change(plan_id: str, request: Request):
    user = _user(request)
    refused = sheet_edit.can_write(user)
    if refused:
        raise HTTPException(403, refused)
    plan = store.rows("SELECT user_email, source FROM sheet_plans WHERE plan_id=%s", (plan_id,))
    if not plan or (plan[0]["user_email"] != user and not _person(request).admin):
        raise HTTPException(404, "Change not found")
    if plan[0]["source"] == "mine":  # the person's own Drive: only they can undo it, with their own access
        if plan[0]["user_email"] != user:
            raise HTTPException(404, "Change not found")
        return await sheet_edit.undo(plan_id, drive_edit.UserSheetIO(user), user)
    return await sheet_edit.undo(plan_id, sheet_edit.IO, user)


@app.get("/api/drive-changes")
def drive_changes(request: Request):
    """File changes (rename / move / Trash / Doc text) made through the agent: your own, or everyone's for admins."""
    user = _user(request)
    who = "" if _person(request).admin else "WHERE user_email=%s"
    rows = store.rows(f"SELECT * FROM drive_changes {who} ORDER BY at DESC, id LIMIT 200", () if not who else (user,))
    out = []
    for r in rows:
        d = json.loads(r.pop("detail") or "{}")
        out.append({**r, "label": d.get("label"), "kind": d.get("kind"), "before": d.get("before"),
                    "after": d.get("after"), "link": d.get("link"),
                    "undoable": r["action"] not in drive_edit.DOC_ACTIONS})
    return out


@app.post("/api/drive-changes/{plan_id}/undo")
def undo_drive_change(plan_id: str, request: Request):
    user = _user(request)
    out = drive_edit.undo(plan_id, user)
    if out["status"] == "missing":
        raise HTTPException(404, "Change not found")
    return out


FILE_DOWNLOAD_TIMEOUT = 60  # seconds


@app.get("/api/files/{file_id}")
async def download_file(file_id: str, request: Request):
    """A file the agent made in one of your chats (Excel, PDF, ...), fetched from Claude."""
    row = store.rows("SELECT * FROM files WHERE file_id=%s", (file_id,))
    if not row:
        raise HTTPException(404, "File not found")
    _own(request, row[0]["conversation_id"])
    if not has_key("anthropic"):
        raise HTTPException(503, "Files are kept by Claude: set ANTHROPIC_API_KEY to download them.")
    try:
        data, _, mime = await asyncio.wait_for(get_provider("anthropic").download(file_id), FILE_DOWNLOAD_TIMEOUT)
    except asyncio.TimeoutError:
        raise HTTPException(504, "Claude did not send the file in time. Try again.")
    except LLMError as e:
        raise HTTPException(502, str(e))
    name = row[0]["name"] or file_id
    return Response(data, media_type=row[0]["mime"] or mime,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


SHEET_FILES = (".xlsx", ".xls", ".csv")


@app.post("/api/files/{file_id}/to-sheet")
async def file_to_sheet(file_id: str, request: Request):
    """An Excel file Claude made, opened as a Google Sheet in your own Drive."""
    row = store.rows("SELECT * FROM files WHERE file_id=%s", (file_id,))
    if not row:
        raise HTTPException(404, "File not found")
    _own(request, row[0]["conversation_id"])
    name = row[0]["name"] or file_id
    if not name.lower().endswith(SHEET_FILES):
        raise HTTPException(400, "Only Excel or CSV files can be opened as a Google Sheet.")
    if not has_key("anthropic"):
        raise HTTPException(503, "Files are kept by Claude: set ANTHROPIC_API_KEY to use them.")
    try:
        data, _, mime = await asyncio.wait_for(get_provider("anthropic").download(file_id), FILE_DOWNLOAD_TIMEOUT)
    except asyncio.TimeoutError:
        raise HTTPException(504, "Claude did not send the file in time. Try again.")
    except LLMError as e:
        raise HTTPException(502, str(e))
    try:
        return await asyncio.to_thread(gsheets.from_file, _user(request), data, name, row[0]["mime"] or mime,
                                       row[0]["conversation_id"])
    except gsheets.SheetError as e:
        raise _sheet_error(e)


@app.get("/api/conversations/{conv_id}")
def conversation(conv_id: str, request: Request):
    _own(request, conv_id)
    msgs = store.messages(conv_id)
    for m in msgs:
        m["meta"] = json.loads(m["meta"] or "{}")
    chat_files.with_thumbs(msgs, conv_id)
    conv = store.rows("SELECT bot_id FROM conversations WHERE id=%s", (conv_id,))
    return {"id": conv_id, "bot": (conv[0]["bot_id"] if conv else None) or store.DEFAULT_BOT, "messages": msgs,
            "sheets": attached_sheets.load(conv_id)}


class ConvPatch(BaseModel):
    title: str


@app.patch("/api/conversations/{conv_id}")
def rename_conversation(conv_id: str, body: ConvPatch, request: Request):
    _own(request, conv_id)
    title = " ".join(body.title.split())[:120]
    if not title:
        raise HTTPException(400, "Title is empty")
    store.execute("UPDATE conversations SET title=%s WHERE id=%s", (title, conv_id))
    return {"ok": True}


@app.delete("/api/conversations/{conv_id}")
def delete_conversation(conv_id: str, request: Request, background: BackgroundTasks):
    _own(request, conv_id)
    background.add_task(chat_files.erase, chat_files.drop_chat(conv_id))
    store.execute("DELETE FROM messages WHERE conversation_id=%s", (conv_id,))
    store.execute("DELETE FROM conversations WHERE id=%s", (conv_id,))
    attached_sheets.forget(conv_id)
    orchestrator.forget(conv_id)
    return {"ok": True}


class FeedbackIn(BaseModel):
    rating: int  # 1 or -1
    note: str = ""


@app.post("/api/messages/{message_id}/feedback")
def feedback(message_id: str, body: FeedbackIn, request: Request):
    msg = store.rows("SELECT conversation_id FROM messages WHERE id=%s", (message_id,))
    _own(request, msg[0]["conversation_id"] if msg else "")
    store.execute("INSERT INTO feedback VALUES (%s,%s,%s,%s) ON CONFLICT (message_id) DO UPDATE "
                  "SET rating = EXCLUDED.rating, note = EXCLUDED.note, created_at = EXCLUDED.created_at",
                  (message_id, body.rating, body.note, time.time()))
    if langfuse.enabled():
        run = store.rows("SELECT id FROM runs WHERE message_id = %s ORDER BY ts DESC LIMIT 1", (message_id,))
        if run:
            langfuse.send_scores([langfuse.thumbs_score(run[0]["id"], body.rating, body.note)])
    return {"ok": True}


# ---- models & routing -----------------------------------------------------

# ---- Run logs and evals (everyone's questions) ---------------------------------------------

@app.get("/api/runs")
def runs(request: Request, status: str = "", flagged: int = 0, source: str = "", rating: str = "", limit: int = 100):
    return {"summary": tracing.summary(7), "runs": tracing.list_runs(status, bool(flagged), source, rating, limit)}


@app.get("/api/runs/{run_id}")
def run_detail(run_id: str, request: Request):
    r = tracing.get_run(run_id)
    if not r:
        raise HTTPException(404, "Run not found")
    return r


@app.get("/api/evals")
def evals_list(request: Request):
    cases = evals.load_cases()
    return {"cases": [{"id": c["id"], "area": c.get("area", ""), "question": c["question"]} for c in cases],
            "suites": evals.list_suites()}


class EvalRunIn(BaseModel):
    model: str = "auto"
    cases: list[str] | None = None


@app.post("/api/evals/run")
async def evals_run(body: EvalRunIn, request: Request):
    user = _user(request)
    try:
        return {"id": evals.start_suite(body.model, body.cases, user or "password login")}
    except RuntimeError as e:
        raise HTTPException(409, str(e))


@app.get("/api/evals/feedback-cases")
def evals_feedback_cases(request: Request):
    return {"cases": tracing.feedback_cases()}


@app.get("/api/evals/{suite_id}")
def evals_get(suite_id: str, request: Request):
    s = evals.get_suite(suite_id)
    if not s:
        raise HTTPException(404, "Eval run not found")
    return s


@app.get("/api/models")
def models():
    disabled = set(store.disabled_models())
    since = time.time() - 30 * 86400
    usage = {r["model"]: r for r in store.rows(
        "SELECT model, COUNT(*) AS calls, SUM(input_tokens + COALESCE(cache_read_tokens,0) + COALESCE(cache_write_tokens,0)) AS input_tokens, SUM(output_tokens) AS output_tokens, "
        "SUM(cost_inr) AS cost_inr FROM usage WHERE ts >= %s GROUP BY model", (since,))}
    out = []
    for m in catalog.all_models():
        u = usage.get(m["id"], {})
        out.append({**m, "enabled": m["id"] not in disabled, "usage_30d": {
            "calls": u.get("calls", 0), "input_tokens": u.get("input_tokens") or 0,
            "output_tokens": u.get("output_tokens") or 0, "cost_inr": round(u.get("cost_inr") or 0, 2)}})
    return {"models": out, "routing": store.routing_policy(),
            "tiers": {t: catalog.tier_candidates(t) for t in ("fast", "main", "power")}, "usd_inr": USD_INR}


class ModelToggle(BaseModel):
    enabled: bool


@app.put("/api/models/{model_id}")
def toggle_model(model_id: str, body: ModelToggle):
    if not catalog.find(model_id):
        raise HTTPException(404, "Model not found")
    disabled = set(store.disabled_models())
    (disabled.discard if body.enabled else disabled.add)(model_id)
    store.set_setting("disabled_models", sorted(disabled))
    return {"ok": True}


class RoutingIn(BaseModel):
    routing: dict[str, str]


@app.put("/api/routing")
def set_routing(body: RoutingIn):
    clean = {k: v for k, v in body.routing.items()
             if k in catalog.DEFAULT_ROUTING and v in {"fast", "main", "power"}}
    store.set_setting("routing", clean)
    return {"routing": store.routing_policy()}


# ---- usage & budget -------------------------------------------------------

def _month_usage(everyone: bool) -> dict:
    """What this month's ₹ were paid for, how much Claude read from its cache, and who spent it (with `everyone`)."""
    since = store.month_start()
    parts = {k: 0.0 for k in ("answers", "writing", "reading", "plain", "other")}
    read = whole = 0
    for r in store.rows(
            "SELECT model, provider, purpose, SUM(cost_inr) AS cost, SUM(input_tokens) AS plain, SUM(output_tokens) AS answers, "
            "SUM(COALESCE(cache_read_tokens,0)) AS reading, SUM(COALESCE(cache_write_tokens,0)) AS writing, "
            "SUM(COALESCE(cache_write_1h_tokens,0)) AS writing_1h FROM usage WHERE ts >= %s GROUP BY model, provider, purpose", (since,)):
        n = {k: int(r[k] or 0) for k in ("plain", "answers", "reading", "writing", "writing_1h")}
        m = catalog.find(r["model"])
        costs = {"plain": catalog.cost_inr(m, n["plain"], 0), "answers": catalog.cost_inr(m, 0, n["answers"]),
                 "reading": catalog.cost_inr(m, 0, 0, n["reading"]),
                 "writing": catalog.cost_inr(m, 0, 0, 0, n["writing"], 0, n["writing_1h"])} if m else {}
        for k, v in costs.items():
            parts[k] += v
        parts["other"] += max(0.0, (r["cost"] or 0) - sum(costs.values()))  # web searches, and models no longer in the list
        if r["provider"] == "anthropic" and r["purpose"] == "agent":
            read += n["reading"]
            whole += n["plain"] + n["reading"] + n["writing"]
    people = None
    if everyone:
        asked = {r["person"]: r["n"] for r in store.rows(
            "SELECT c.user_email AS person, COUNT(*) AS n FROM messages m JOIN conversations c ON c.id = m.conversation_id "
            "WHERE m.role = 'user' AND m.created_at >= %s GROUP BY c.user_email", (since,))}
        # "" = chats with the setup password, deleted chats, and work in the background
        people = [{"person": r["person"], "questions": asked.get(r["person"], 0), "cost_inr": round(r["cost"] or 0, 2)}
                  for r in store.rows(
                      "SELECT COALESCE(c.user_email, '') AS person, SUM(u.cost_inr) AS cost FROM usage u "
                      "LEFT JOIN conversations c ON c.id = u.conversation_id WHERE u.ts >= %s GROUP BY 1 "
                      "ORDER BY 2 DESC, 1 DESC", (since,))]
    return {"parts": [{"key": k, "cost_inr": round(v, 2)} for k, v in parts.items() if round(v, 2) > 0],
            "from_cache_pct": round(100 * read / whole) if whole else None, "people": people}


@app.get("/api/usage")
def usage(request: Request):
    total = store.rows("SELECT COALESCE(SUM(cost_inr),0) AS s, COUNT(*) AS calls FROM usage")[0]
    by_model = store.rows("SELECT model, provider, COUNT(*) AS calls, SUM(cost_inr) AS cost_inr, "
                          "SUM(input_tokens + COALESCE(cache_read_tokens,0) + COALESCE(cache_write_tokens,0)) AS input_tokens, SUM(output_tokens) AS output_tokens, "
                          "SUM(COALESCE(cache_read_tokens,0)) AS cache_read_tokens, "
                          "SUM(COALESCE(cache_write_tokens,0)) AS cache_write_tokens "
                          "FROM usage GROUP BY model, provider ORDER BY cost_inr DESC")
    by_purpose = store.rows("SELECT purpose, COUNT(*) AS calls, SUM(cost_inr) AS cost_inr FROM usage GROUP BY purpose")
    days = _daily(store.rows("SELECT ts, cost_inr FROM usage WHERE ts >= %s", (time.time() - 30 * 86400,)))
    questions = store.rows("SELECT COUNT(*) AS n FROM messages WHERE role='user'")[0]["n"]
    labels = {m["id"]: m["label"] for m in catalog.all_models()}
    for r in by_model:
        r["label"] = labels.get(r["model"], r["model"])
        r["cost_inr"] = round(r["cost_inr"] or 0, 2)
    return {
        "total_spent_inr": round(total["s"], 2), "calls": total["calls"], "questions": questions,
        "month_spent_inr": round(store.month_spend_inr(), 2),
        "monthly_budget_inr": MONTHLY_BUDGET_INR, "total_budget_inr": TOTAL_BUDGET_INR,
        "by_model": by_model, "by_purpose": by_purpose, "days": days, "month": _month_usage(_person(request).admin),
    }


def _daily(entries: list[dict]) -> list[dict]:
    """Group usage by local calendar day (done here: not every Postgres build ships time zone data)."""
    tz = ZoneInfo(APP_TZ)
    by_day: dict[str, dict] = {}
    for e in entries:
        day = datetime.fromtimestamp(e["ts"], tz).date().isoformat()
        d = by_day.setdefault(day, {"day": day, "cost_inr": 0.0, "calls": 0})
        d["cost_inr"] += e["cost_inr"] or 0
        d["calls"] += 1
    return [by_day[k] for k in sorted(by_day)]


# ---- memory, verified queries, artifacts ----------------------------------

class TextIn(BaseModel):
    text: str


@app.get("/api/memory")
def memory():
    return {"memory": store.rows("SELECT * FROM memory ORDER BY created_at DESC"),
            "verified_queries": store.rows("SELECT * FROM verified_queries ORDER BY created_at DESC")}


@app.post("/api/memory")
def add_memory(body: TextIn):
    if not body.text.strip():
        raise HTTPException(400, "Text is empty")
    store.execute("INSERT INTO memory VALUES (%s,%s,%s)", (_new_id(), body.text.strip(), time.time()))
    return {"ok": True}


@app.delete("/api/memory/{mem_id}")
def delete_memory(mem_id: str):
    store.execute("DELETE FROM memory WHERE id=%s", (mem_id,))
    return {"ok": True}


# ---- the person's own memory (Your memory page; the AI saves with memory_save) ---------------

def _own_email(request: Request) -> str:
    email = _user(request)
    if not email:
        raise HTTPException(400, personal_memory.NO_EMAIL)
    return email


@app.get("/api/my-memory")
def my_memory(request: Request):
    return {"lines": personal_memory.lines(_user(request))}


@app.post("/api/my-memory")
def add_my_memory(body: TextIn, request: Request):
    try:
        return personal_memory.save(_own_email(request), body.text)
    except ToolInputError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/my-memory/{mem_id}")
def forget_my_memory(mem_id: str, request: Request):
    if not personal_memory.forget(_own_email(request), mem_id):
        raise HTTPException(404, "This line is not in your memory.")
    return {"ok": True}


class VerifiedIn(BaseModel):
    question: str
    sql: str


@app.post("/api/verified-queries")
def add_verified(body: VerifiedIn):
    store.execute("INSERT INTO verified_queries VALUES (%s,%s,%s,%s)", (_new_id(), body.question, body.sql, time.time()))
    return {"ok": True}


@app.delete("/api/verified-queries/{qid}")
def delete_verified(qid: str):
    store.execute("DELETE FROM verified_queries WHERE id=%s", (qid,))
    return {"ok": True}


class ArtifactIn(BaseModel):
    title: str
    columns: list[str]
    rows: list[list]
    sql: str = ""


@app.get("/api/artifacts")
def artifacts(request: Request):
    p = _person(request)
    out = [a for a in store.rows("SELECT * FROM artifacts ORDER BY created_at DESC") if _sees_report(p, a)]
    for a in out:
        a["columns"], a["rows"] = json.loads(a["columns"]), json.loads(a["rows"])
    return out


@app.post("/api/artifacts")
def add_artifact(body: ArtifactIn, request: Request):
    aid = _new_id()
    store.execute("INSERT INTO artifacts (id, title, columns, rows, sql, created_at, created_by) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                  (aid, body.title, json.dumps(body.columns), json.dumps(body.rows, default=str), body.sql, time.time(),
                   _user(request)))
    return {"ok": True, "id": aid}


class ArtifactPatch(BaseModel):
    sheet_url: str


@app.patch("/api/artifacts/{aid}")
def patch_artifact(aid: str, body: ArtifactPatch, request: Request):
    """Remember the Google Sheet made from a saved report."""
    if not body.sheet_url.startswith("https://docs.google.com/spreadsheets/"):
        raise HTTPException(400, "Only Google Sheet links can be saved.")
    _artifact(aid, request)
    store.execute("UPDATE artifacts SET sheet_url=%s WHERE id=%s", (body.sheet_url, aid))
    return {"ok": True}


def _artifact(aid: str, request: Request) -> dict:
    found = store.rows("SELECT * FROM artifacts WHERE id=%s", (aid,))
    if not found or not _sees_report(_person(request), found[0]):
        raise HTTPException(404, "Saved report not found")
    a = found[0]
    a["columns"], a["rows"] = json.loads(a["columns"]), json.loads(a["rows"])
    return a


@app.get("/api/artifacts/{aid}/csv")
def artifact_csv(aid: str, request: Request):
    a = _artifact(aid, request)
    name = re.sub(r"[^\w\- ]+", "", a["title"] or "").strip()[:60] or "report"
    return Response(gsheets.csv_bytes(a["columns"], a["rows"]), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name + '.csv')}"})


@app.post("/api/artifacts/{aid}/sheet")
def artifact_sheet(aid: str, request: Request):
    """A Google Sheet of a saved report (its saved rows), remembered on the report."""
    a = _artifact(aid, request)
    try:
        out = gsheets.create(_user(request), a["title"], [{"name": "Report", "columns": a["columns"], "rows": a["rows"]}])
    except gsheets.SheetError as e:
        raise _sheet_error(e)
    store.execute("UPDATE artifacts SET sheet_url=%s WHERE id=%s", (out["url"], aid))
    return out


# ---- reports: CSV and Google Sheet from a chat answer -------------------------------

def _report_sql(request: Request, message_id: str, step_id: str) -> tuple[str, str]:
    """(sql, title) of a database step in one of the caller's own saved answers. The client never sends SQL."""
    msg = store.rows("SELECT conversation_id, meta, created_at FROM messages WHERE id=%s AND role='assistant'",
                     (message_id,))
    if not msg or not store.owns_conversation(msg[0]["conversation_id"], _user(request)):
        raise HTTPException(404, "Report not found")
    steps = json.loads(msg[0]["meta"] or "{}").get("steps") or []
    call = next((s for s in steps if s.get("type") == "tool_call" and s.get("id") == step_id
                 and s.get("name") == "sql_query"), None)
    if not call or not (call.get("input") or {}).get("sql"):
        raise HTTPException(404, "Report not found")
    asked = store.rows("SELECT content FROM messages WHERE conversation_id=%s AND role='user' AND created_at<=%s "
                       "ORDER BY created_at DESC LIMIT 1", (msg[0]["conversation_id"], msg[0]["created_at"]))
    title = re.sub(r"\s+", " ", asked[0]["content"] if asked else "").strip()[:90] or "BSM AI report"
    return call["input"]["sql"], title


def _sheet_error(e: Exception) -> HTTPException:
    return HTTPException(400, str(e))


@app.get("/api/exports/csv")
def report_csv(message: str, step: str, request: Request):
    sql, title = _report_sql(request, message, step)
    try:
        cols, rows, _ = gsheets.sql_rows(sql)
    except gsheets.SheetError as e:
        raise _sheet_error(e)
    name = re.sub(r"[^\w\- ]+", "", title).strip()[:60] or "report"
    return Response(gsheets.csv_bytes(cols, rows), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name + '.csv')}"})


class ReportSheetIn(BaseModel):
    message: str
    step: str
    title: str = ""


@app.post("/api/exports/sheet")
def report_sheet(body: ReportSheetIn, request: Request):
    sql, title = _report_sql(request, body.message, body.step)
    conv = store.rows("SELECT conversation_id FROM messages WHERE id=%s", (body.message,))[0]["conversation_id"]
    try:
        return gsheets.create(_user(request), body.title or title, [{"name": "Report", "sql": sql}], conv)
    except gsheets.SheetError as e:
        raise _sheet_error(e)


@app.get("/api/exports")
def exports_list(request: Request):
    """Saved reports (shared, as Saved tables were) and the Google Sheets made for you."""
    saved = artifacts(request)
    sheets = store.rows("SELECT id, title, url, tabs, conversation_id, created_at FROM sheets_made WHERE user_email=%s "
                        "AND user_email <> '' ORDER BY created_at DESC LIMIT 200", (_user(request).lower(),))
    for s in sheets:
        s["tabs"] = json.loads(s["tabs"] or "[]")
    return {"saved": saved, "sheets": sheets}


@app.delete("/api/artifacts/{aid}")
def delete_artifact(aid: str, request: Request):
    _artifact(aid, request)
    store.execute("DELETE FROM artifacts WHERE id=%s", (aid,))
    return {"ok": True}


# ---- departments: weekly FMS scores (admins only) ----------------------------------

class DepartmentIn(BaseModel):
    name: str = ""


class DepartmentPatch(BaseModel):
    name: str | None = None
    position: int | None = None


class TabIn(BaseModel):
    tab: str
    layout: dict


class SystemPreviewIn(BaseModel):
    spreadsheet_id: str = ""
    tab: str = ""
    source: str = "shared"
    system_id: str = ""  # the system it is for, when it is in the list already


class SystemIn(BaseModel):
    name: str = ""
    kind: str = "fms"
    source: str = "shared"
    spreadsheet_id: str = ""
    tab: str = ""
    link: str = ""
    layout: dict | None = None
    more: list[TabIn] = []


class DeptSettingsIn(BaseModel):
    week_start: int = 0
    yellow: float = -10
    red: float = -25


def _dept_call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'\"")) from e
    except (ValueError, ToolInputError) as e:
        raise HTTPException(400, str(e)) from e


@app.get("/api/departments")
def departments_overview(request: Request, week: str = ""):
    return _dept_call(departments.overview, week or None, None, _only(request))


@app.post("/api/departments")
def department_add(body: DepartmentIn, request: Request):
    _all_departments(request)
    return _dept_call(departments.add_department, body.name)


@app.get("/api/departments/settings")
def department_settings(request: Request):
    return departments.get_settings()


@app.put("/api/departments/settings")
def department_settings_save(body: DeptSettingsIn, request: Request):
    _all_departments(request)
    return _dept_call(departments.save_settings, body.model_dump())


@app.post("/api/departments/refresh")
async def departments_refresh(request: Request):
    _all_departments(request)
    return {"systems": await departments.refresh_all()}


@app.post("/api/departments/systems/preview")
async def department_system_preview(body: SystemPreviewIn, request: Request):
    email = _user(request)
    if not body.spreadsheet_id.strip():
        raise HTTPException(400, "Pick a sheet or paste its link")
    await asyncio.to_thread(_sheet_access, request, body.spreadsheet_id)
    if body.system_id:
        await asyncio.to_thread(_system_access, request, body.system_id)
    try:
        return await departments.preview(body.spreadsheet_id.strip(), body.tab, body.source, email, body.system_id)
    except (ValueError, ToolInputError) as e:
        raise HTTPException(400, str(e)) from e


@app.delete("/api/departments/systems/{sid}")
def department_system_remove(sid: str, request: Request):
    _system_access(request, sid)
    _dept_call(departments.remove_system, sid)
    return {"ok": True}


@app.get("/api/departments/{dept_id}")
def department_get(dept_id: str, request: Request, week: str = ""):
    _department_access(request, dept_id)
    return _dept_call(departments.department_detail, dept_id, week or None)


@app.patch("/api/departments/{dept_id}")
def department_patch(dept_id: str, body: DepartmentPatch, request: Request):
    _department_access(request, dept_id)
    return _dept_call(departments.update_department, dept_id, body.name, body.position)


@app.delete("/api/departments/{dept_id}")
def department_delete(dept_id: str, request: Request):
    _all_departments(request)
    _dept_call(departments.delete_department, dept_id)
    return {"ok": True}


@app.post("/api/departments/{dept_id}/systems")
async def department_system_add(dept_id: str, body: SystemIn, request: Request):
    _department_access(request, dept_id)
    _sheet_access(request, body.spreadsheet_id)
    email = _user(request)
    system = _dept_call(departments.add_system, dept_id, name=body.name, kind=body.kind, source=body.source,
                        spreadsheet_id=body.spreadsheet_id.strip(), tab=body.tab, link=body.link.strip(),
                        layout=body.layout, more=[m.model_dump() for m in body.more], added_by=email)
    return {"system": system, "refresh": await departments.first_read(system["id"])}


@app.get("/api/departments/{dept_id}/jobs")
def department_jobs(dept_id: str, request: Request, system: str = "", doer: str = "", week: str = "",
                    late: bool = False, weeks: int = 1, stage: str = ""):
    _department_access(request, dept_id)
    return _dept_call(departments.jobs, dept_id, system or None, doer or None, week or None, late,
                      weeks=weeks, stage=stage or None)


@app.get("/api/fms/weak-spots")
def fms_weak_spots(request: Request, weeks: int = 4, week: str = ""):
    """The weakest systems, stages and doers over 1-8 weeks, in the departments this person sees."""
    return _dept_call(departments.weak_spots, weeks, week or None, _only(request))


@app.get("/api/fms/by-system")
def fms_by_system(request: Request, weeks: int = 1, week: str = ""):
    """Every system side by side: planned, done, score, delay; and those without numbers. Own departments only."""
    return _dept_call(departments.by_system, weeks, week or None, _only(request))


@app.get("/api/fms/by-doer")
def fms_by_doer(request: Request, weeks: int = 4, week: str = ""):
    """Every doer in one list, best score first; those with too few jobs to rank apart. Own departments only."""
    return _dept_call(departments.by_doer, weeks, week or None, _only(request))


def _fms_scope(request: Request, department: str, system: str) -> None:
    if department:
        _department_access(request, department)
    if system:
        _system_access(request, system)


@app.get("/api/fms/dashboard")
def fms_board(request: Request, weeks: int = 1, department: str = "", system: str = "", doer: str = "",
              start: date | None = None, end: date | None = None):
    """The dashboard: of all own departments, or of one department, one system, or one doer of a department. `start` and
    `end`: days picked by hand, instead of `weeks`."""
    _fms_scope(request, department, system)
    return _dept_call(fms_dashboard.build, weeks, department, system, doer, _only(request), first=start, last=end)


@app.get("/api/fms/jobs")
def fms_board_jobs(request: Request, what: str, weeks: int = 1, department: str = "", system: str = "", doer: str = "", stage: str = "",
                   tab: str = "", start: date | None = None, end: date | None = None):
    """The jobs behind one of the dashboard's counts, most days first."""
    _fms_scope(request, department, system)
    return _dept_call(fms_dashboard.jobs, what, weeks, department, system, doer, stage, tab, _only(request), first=start, last=end)


# ---- FMS follow-up: doer list, reminders, Monday report, My score ------------------------------

class FmsImportIn(BaseModel):
    text: str


class DoerIn(BaseModel):
    department_id: str
    doer: str
    phone: str = ""
    email: str = ""
    emp_id: str | None = None  # None: the page did not ask


class HeadIn(BaseModel):
    department_id: str
    name: str = ""
    phone: str = ""


class ReminderTextIn(BaseModel):
    doer: str = ""
    head: str = ""


class ReminderOpenedIn(BaseModel):
    department_id: str
    kind: str
    name: str = ""


@app.get("/api/fms/doers")
def fms_doer_list(request: Request):
    return fms_doers.listing(_only(request))


@app.put("/api/fms/doers")
def fms_doer_save(body: DoerIn, request: Request):
    _department_access(request, body.department_id)
    return _dept_call(fms_doers.save, body.department_id, body.doer, body.phone, body.email, _user(request), body.emp_id)


@app.post("/api/fms/doers/import")
def fms_doer_paste(body: FmsImportIn, request: Request):
    return _dept_call(fms_doers.paste, body.text, _only(request), _user(request))


class DoerName(BaseModel):
    department_id: str
    doer: str = Field(max_length=300)


class WhoIsIn(BaseModel):
    doers: list[DoerName] = Field(min_length=1, max_length=200)
    code: str = ""       # the employee; "" = nobody of the list
    apart: bool = False  # not the person of the same name


@app.get("/api/fms/people")
def fms_people_overview(request: Request):
    """The employee list, how many doers are tied to an employee, and the names that are not."""
    return fms_people.overview(_only(request))


@app.post("/api/fms/people")
def fms_people_say(body: WhoIsIn, request: Request):
    """Says which employee doers are, and scores again."""
    for d in body.doers:
        _department_access(request, d.department_id)
    _dept_call(fms_people.say, [(d.department_id, d.doer) for d in body.doers], body.code, _user(request), body.apart)
    departments.settle_people()
    return fms_people.overview(_only(request))


@app.get("/api/fms/employees")
def fms_employee_search(q: str = ""):
    return {"employees": fms_people.search(q[:100])}


@app.post("/api/fms/employees")
async def fms_employee_list(request: Request):
    """The company's employee list (form field `file`, .xlsx or .csv) in place of the one there."""
    _all_departments(request)
    size = request.headers.get("content-length", "")
    if not size.isdigit():
        raise HTTPException(411, "The size of the file is missing.")
    if int(size) > fms_employees.MAX_BYTES + 10_000:  # refused before it is read; the rest is the form around the file
        raise HTTPException(413, f"This file is over {fms_employees.MAX_BYTES // 1_000_000} MB.")
    async with request.form(max_files=1, max_fields=1) as form:
        file = form.get("file")
        if file is None or isinstance(file, str):
            raise HTTPException(400, "No file received.")
        data, name = await file.read(), file.filename or ""

    def take() -> dict:
        out = _dept_call(fms_people.save_list, name, data, _user(request))
        departments.settle_people()
        return out
    return await asyncio.to_thread(take)


@app.put("/api/fms/heads")
def fms_head_save(body: HeadIn, request: Request):
    _department_access(request, body.department_id)
    return _dept_call(fms_doers.save_head, body.department_id, body.name, body.phone, _user(request))


@app.get("/api/fms/reminders")
def fms_reminders(request: Request):
    """Today's messages, ready to open in WhatsApp. Nothing is sent from here."""
    return fms_remind.listing(_only(request))


@app.put("/api/fms/reminders/text")
def fms_reminder_text(body: ReminderTextIn, request: Request):
    _all_departments(request)
    return _dept_call(fms_remind.save_texts, body.doer, body.head)


@app.post("/api/fms/reminders/opened")
def fms_reminder_opened(body: ReminderOpenedIn, request: Request):
    _department_access(request, body.department_id)
    _dept_call(fms_remind.opened, body.department_id, body.kind, body.name, _user(request))
    return {"ok": True}


@app.get("/api/fms/reports")
def fms_reports(request: Request, week: str = ""):
    return _dept_call(fms_report.read, week or None, _only(request))


@app.get("/api/my-score")
def my_score(request: Request):
    return fms_doers.my_score(_user(request))


# ---- FMS panel (admins only): system list import, setup, accuracy check ----------------------

@app.post("/api/fms/import")
def fms_import_list(body: FmsImportIn, request: Request):
    _all_departments(request)
    email = _user(request)
    rows = _dept_call(fms_import.parse, body.text)
    return _dept_call(departments.import_systems, rows, email)


class FmsSetupIn(BaseModel):
    source: str = "shared"
    spreadsheet_id: str
    tab: str = ""
    layout: dict
    more: list[TabIn] | None = None  # the other tabs that count; None: the page did not ask


@app.get("/api/fms")
def fms_panel(request: Request):
    return departments.panel(_only(request), _user(request))


@app.put("/api/fms/systems/{sid}/setup")
async def fms_system_setup(sid: str, body: FmsSetupIn, request: Request):
    _system_access(request, sid)
    _sheet_access(request, body.spreadsheet_id)
    try:
        refresh = await departments.setup_system(sid, source=body.source, spreadsheet_id=body.spreadsheet_id.strip(),
                                                 tab=body.tab, layout=body.layout, by=_user(request),
                                                 more=None if body.more is None else [m.model_dump() for m in body.more])
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'\"")) from e
    except (ValueError, ToolInputError) as e:
        raise HTTPException(400, str(e)) from e
    return {"refresh": refresh}


@app.post("/api/fms/systems/{sid}/skill/redraft")
async def fms_skill_redraft(sid: str, request: Request):
    _system_access(request, sid)
    try:
        return await departments.redraft_skill(sid)
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'\"")) from e
    except (ValueError, ToolInputError) as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/fms/systems/{sid}/match")
async def fms_system_match(sid: str, request: Request):
    """Read the sheet now and compare its own score tab with BSM AI's counts. Nothing is written to the sheet."""
    _system_access(request, sid)
    try:
        return await departments.match_now(sid)
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'\"")) from e
    except (ValueError, LookupError) as e:
        raise HTTPException(400, str(e)) from e


class FmsAnswerIn(BaseModel):
    key: str
    value: dict


class FmsAnswersIn(BaseModel):
    answers: list[FmsAnswerIn]


@app.get("/api/fms/questions")
def fms_questions_open(request: Request):
    """The connected systems this person sees, with how many questions about their sheet are open."""
    return fms_answers.overview(_only(request))


@app.get("/api/fms/systems/{sid}/book")
def fms_system_book(sid: str, request: Request):
    """Every tab of the system's sheets as BSM AI understood it: what it is for, its columns and their logic."""
    _system_access(request, sid)
    return _dept_call(fms_shelf.of_system, sid, _person(request))


@app.post("/api/fms/systems/{sid}/book")
async def fms_system_book_again(sid: str, request: Request):
    """Read all tabs of the system's sheets again now. Nothing is written to them."""
    _system_access(request, sid)
    try:
        await fms_shelf.read(sid)
        return await asyncio.to_thread(fms_shelf.of_system, sid, _person(request))
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'\"")) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.get("/api/fms/systems/{sid}/questions")
def fms_system_questions(sid: str, request: Request):
    _system_access(request, sid)
    return _dept_call(fms_answers.of_system, sid)


@app.put("/api/fms/systems/{sid}/answers")
async def fms_system_answers(sid: str, body: FmsAnswersIn, request: Request):
    _system_access(request, sid)
    try:
        return await fms_answers.answer(sid, [a.model_dump() for a in body.answers], _user(request))
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'\"")) from e
    except (ValueError, ToolInputError) as e:
        raise HTTPException(400, str(e)) from e


class FmsMasterIn(BaseModel):
    link: str = ""
    tab: str = ""
    source: str = "shared"


@app.put("/api/fms/master")
async def fms_master_set(body: FmsMasterIn, request: Request):
    """Connect the company's system list sheet (like "System Creation FMS" -> System Details) and read it now."""
    _all_departments(request)
    email = _user(request)
    try:
        return await departments.set_master(body.link, body.tab, body.source, email)
    except (ValueError, ToolInputError) as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/fms/master/sync")
async def fms_master_sync(request: Request):
    _all_departments(request)
    return await departments.sync_master()


@app.post("/api/fms/connect-all")
async def fms_connect_all(request: Request):
    """Start looking for the stages of every system that needs setup, then connect those that leave nothing to check;
    the panel polls GET /api/fms for progress."""
    _all_departments(request)
    if not departments.AUTODETECT["running"]:
        departments.AUTODETECT.update(running=True, step="find", done=0, total=0, found=0, failed=0, connected=0)
        _in_background(departments.connect_all())
    return dict(departments.AUTODETECT)


class FmsAcceptIn(BaseModel):
    tabs: list[str] | None = None  # the ticked tabs; None: as BSM AI proposed


@app.post("/api/fms/systems/{sid}/accept")
async def fms_system_accept(sid: str, request: Request, body: FmsAcceptIn | None = None):
    _system_access(request, sid)
    try:
        return {"refresh": await departments.accept(sid, body.tabs if body else None)}
    except KeyError as e:
        raise HTTPException(404, str(e).strip("'\"")) from e
    except (ValueError, ToolInputError) as e:
        raise HTTPException(400, str(e)) from e


class FmsCheckIn(BaseModel):
    sheet_id: str
    source: str = "shared"
    tab: str = "Task Count"
    doer: str = ""


@app.post("/api/fms/check")
async def fms_check_run(body: FmsCheckIn, request: Request):
    _all_departments(request)
    email = _user(request)
    if not body.sheet_id.strip():
        raise HTTPException(400, "Pick a scoring sheet")
    try:
        return await departments.run_check(sheet_id=body.sheet_id.strip(), source=body.source, tab=body.tab,
                                           doer=body.doer, email=email)
    except (ValueError, ToolInputError) as e:
        raise HTTPException(400, str(e)) from e


@app.get("/api/fms/check/{sid}/jobs")
def fms_check_jobs(sid: str, request: Request, doer: str = "", date_from: str = "", date_to: str = ""):
    _system_access(request, sid)
    try:
        start, end = date.fromisoformat(date_from), date.fromisoformat(date_to)
    except ValueError as e:
        raise HTTPException(400, "Give date_from and date_to as YYYY-MM-DD") from e
    return _dept_call(departments.check_jobs, sid, doer, start, end)


# ---- reports & alerts, business watch -------------------------------------

class ReportIn(BaseModel):
    name: str
    question: str
    schedule: str
    channel: str
    enabled: bool = True


@app.get("/api/reports")
def reports(request: Request):
    out = store.rows("SELECT * FROM reports ORDER BY name")
    if not _person(request).can("company_data"):
        out = [{**r, "last_result": None} for r in out]
    return out


@app.post("/api/reports")
def add_report(body: ReportIn):
    store.execute("INSERT INTO reports VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                  (_new_id(), body.name, body.question, body.schedule, body.channel, int(body.enabled), None, None))
    return {"ok": True}


@app.patch("/api/reports/{rid}")
def toggle_report(rid: str, body: ModelToggle):
    store.execute("UPDATE reports SET enabled=%s WHERE id=%s", (int(body.enabled), rid))
    return {"ok": True}


@app.delete("/api/reports/{rid}")
def delete_report(rid: str):
    store.execute("DELETE FROM reports WHERE id=%s", (rid,))
    return {"ok": True}


@app.post("/api/reports/{rid}/run")
async def run_report(rid: str, request: Request):
    if not _person(request).can("company_data"):
        raise HTTPException(403, "Running a report needs 'Company data in chat'. Ask your admin.")
    r = store.rows("SELECT * FROM reports WHERE id=%s", (rid,))
    if not r:
        raise HTTPException(404, "Report not found")
    conv_id, _ = store.ensure_conversation(None, f"[Report] {r[0]['name']}")
    answer, summary = "", {}
    trace = tracing.Trace("report", conv_id, "", None, r[0]["question"])
    # Never with FMS data, whoever presses Run: everyone who can open Reports sees the result.
    async for ev in orchestrator.run(conv_id, r[0]["question"], "auto", person=access.SYSTEM):
        trace.see(ev)
        if ev["type"] == "approval_required":  # scheduled runs never take write actions
            orchestrator.resolve_approval(ev["approval_id"], "reject")
        elif ev["type"] in ("answer", "error"):
            answer = ev.get("text") or ev.get("message", "")
        elif ev["type"] == "done":
            summary = ev
    trace.finish()
    store.execute("UPDATE reports SET last_run=%s, last_result=%s WHERE id=%s", (time.time(), answer, rid))
    return {"answer": answer, "summary": summary}


class WatchIn(BaseModel):
    name: str
    sql: str
    op: str
    threshold: float
    channel: str


@app.get("/api/watches")
def watches(request: Request):
    p = _person(request)
    return [w for w in store.rows("SELECT * FROM watches ORDER BY name") if access.can_run_sql(p, w["sql"])]


@app.post("/api/watches")
def add_watch(body: WatchIn, request: Request):
    if body.op not in {">", "<", ">=", "<="}:
        raise HTTPException(400, "op must be >, <, >= or <=")
    if not access.can_run_sql(_person(request), body.sql):
        raise HTTPException(403, access.NO_ACCESS)
    store.execute("INSERT INTO watches VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                  (_new_id(), body.name, body.sql, body.op, body.threshold, body.channel, 1, None, None))
    return {"ok": True}


@app.delete("/api/watches/{wid}")
def delete_watch(wid: str):
    store.execute("DELETE FROM watches WHERE id=%s", (wid,))
    return {"ok": True}


@app.post("/api/watches/check")
def check_watches(request: Request):
    out = []
    for w in watches(request):
        if not w["enabled"]:
            continue
        try:
            res = tools.sql_query({"sql": w["sql"]})
            value = float(res["rows"][0][0]) if res["rows"] else 0.0
            hit = {">": value > w["threshold"], "<": value < w["threshold"],
                   ">=": value >= w["threshold"], "<=": value <= w["threshold"]}[w["op"]]
            store.execute("UPDATE watches SET last_value=%s, last_checked=%s WHERE id=%s", (value, time.time(), w["id"]))
            out.append({"id": w["id"], "value": value, "alert": hit})
        except (tools.ToolInputError, psycopg.Error, ValueError, IndexError) as e:
            out.append({"id": w["id"], "error": str(e)})
    return out


# ---- plugins --------------------------------------------------------------

@app.get("/api/plugins")
def plugins(request: Request):
    p_ = _person(request)
    out = store.rows("SELECT * FROM plugins ORDER BY enabled DESC, name")
    live = {s.plugin_id for s in mcp_hub.SERVERS.values()}
    pcs = {f"pc_{d}" for d in office_pc.active_ids()}
    out = [p for p in out if (not p["id"].startswith("mcp_") or p["id"] in live) and (not p["id"].startswith("pc_") or p["id"] in pcs)]
    for p in out:
        p["tools"], p["needs_approval"] = json.loads(p["tools"]), json.loads(p["needs_approval"])
        settings = json.loads(p.pop("settings") or "{}")  # raw settings never leave the server
        p["mcp"] = {k: settings.get(k) for k in ("error", "kind", "builtin", "mode", "setup_hint", "url_host")} \
            if p["id"].startswith("mcp_") else None
        p["pc"] = office_pc.status(p["id"][3:]) if p["id"].startswith("pc_") else None
    if p_.can("connectors"):
        return out
    # Without the Connectors module: the person's own Chrome and PC, and plain names for someone who edits bots.
    own = {"chrome": p_.can("chrome"), office_pc.PERSONAL: p_.can("computer")}
    return [p if own.get(p["id"]) else {**p, "tools": [], "needs_approval": [], "mcp": None, "pc": None}
            for p in out if own.get(p["id"]) or p_.can("bots")]


@app.patch("/api/plugins/{pid}")
def toggle_plugin(pid: str, body: ModelToggle, request: Request):
    if pid in ("chrome", office_pc.PERSONAL):  # AI in people's own Chrome / PC: only an admin decides
        if not _person(request).admin:
            raise HTTPException(403, "Only an admin can switch this for everyone.")
    p = store.rows("SELECT status FROM plugins WHERE id=%s", (pid,))
    if not p:
        raise HTTPException(404, "Connector not found")
    if body.enabled and p[0]["status"] == "not_connected":
        raise HTTPException(400, "This connector is not built yet")
    store.execute("UPDATE plugins SET enabled=%s WHERE id=%s", (int(body.enabled), pid))
    return {"ok": True}


@app.post("/api/plugins/{pid}/reconnect")
def reconnect_plugin(pid: str):
    if not pid.startswith("mcp_") or not mcp_hub.request_reconnect(pid[4:]):
        raise HTTPException(404, "This MCP server is not running")
    return {"ok": True}


# ---- office PC connector (apps/pc_connector) ----------------------------------

class PcDeviceIn(BaseModel):
    name: str


@app.post("/api/pc/devices")
def add_pc_device(body: PcDeviceIn, request: Request):
    """Pair an office PC. The key is shown only in this reply."""
    return office_pc.create_device(body.name)


class PcLinkIn(BaseModel):
    challenge: str
    pc: str
    kind: Literal["pc", "phone"] = "pc"


class PcLinkExchangeIn(BaseModel):
    code: str
    verifier: str


@app.post("/api/pc/link")
def start_pc_link(body: PcLinkIn, request: Request):
    """The /link page: the signed-in person approves pairing the desktop app on this computer."""
    user = _user(request)
    if not user:
        raise HTTPException(400, "Sign in with Google to connect a PC.")
    try:
        return {"code": pc_link.start(user, body.challenge, body.pc, body.kind)}
    except pc_link.LinkError as e:
        raise HTTPException(e.status, e.message)


@app.post("/api/pc/link/exchange")
def exchange_pc_link(body: PcLinkExchangeIn):
    """The desktop app trades the one-time code (plus its PKCE verifier) for a device key and a login."""
    try:
        return pc_link.exchange(body.code, body.verifier)
    except pc_link.LinkError as e:
        raise HTTPException(e.status, e.message)


@app.get("/api/desktop/version")
def desktop_version():
    return {"version": pc_link.DESKTOP_VERSION, "url": pc_link.DESKTOP_URL}


@app.get("/api/phone/version")
def phone_version():
    url = pc_link.phone_url()
    return {"version": pc_link.PHONE_VERSION, "url": url, "sha256_url": url + ".sha256"}


@app.post("/api/pc/mine")
def add_my_pc(body: PcDeviceIn, request: Request):
    """Pair this person's own PC ("Computer control"). The key is shown only in this reply."""
    user = _user(request)
    if not user:
        raise HTTPException(400, "Sign in with Google to connect your PC.")
    return office_pc.create_device(body.name, owner=user)


def _pc_scope(request: Request, device_id: str = "") -> str | None:
    """None = any PC (an admin; or this company PC, for someone who may edit connectors); otherwise the person's own
    email (only their own PCs)."""
    p = _person(request)
    company = bool(device_id) and p.can("connectors", access.EDIT) and not office_pc.owner_of(device_id)
    return None if p.admin or company else p.email


@app.get("/api/pc/devices")
def pc_devices(request: Request):
    scope = _pc_scope(request)
    return office_pc.list_devices(scope) if scope != "" else []


@app.delete("/api/pc/devices/{device_id}")
async def remove_pc_device(device_id: str, request: Request):
    scope = _pc_scope(request, device_id)
    if scope == "" or not await asyncio.to_thread(office_pc.revoke_device, device_id, scope):
        raise HTTPException(404, "Office PC not found")
    await office_pc.disconnect(device_id)
    return {"ok": True}


class PcScreenIn(BaseModel):
    enabled: bool


@app.put("/api/pc/devices/{device_id}/screen")
def pc_screen_switch(device_id: str, body: PcScreenIn, request: Request):
    """The PC's Screen control switch (admin, or the owner of a personal PC); the PC's config.toml must allow it too."""
    scope = _pc_scope(request, device_id)
    if scope == "" or not office_pc.set_screen(device_id, body.enabled, scope):
        raise HTTPException(404, "Office PC not found")
    return {"ok": True, "enabled": body.enabled}


@app.websocket("/api/pc/connect")
async def pc_connect(ws: WebSocket):
    """The office PC dials in here with its device key (the PC never accepts connections)."""
    key = auth.bearer(ws.headers.get("authorization"))
    device = await asyncio.to_thread(office_pc.device_for_key, key)
    if not device:
        await ws.close(code=office_pc.REVOKED)
        return
    await office_pc.serve(ws, device)


# ---- Chrome extension (apps/chrome_extension) ---------------------------------

class ChromeDeviceIn(BaseModel):
    name: str = "Chrome"


@app.post("/api/chrome/devices")
def add_chrome(body: ChromeDeviceIn, request: Request):
    """Pair this person's Chrome. The key is shown only in this reply."""
    user = _user(request)
    if not user:
        raise HTTPException(400, "Sign in with Google to connect Chrome.")
    return chrome_link.create_device(user, body.name)


@app.get("/api/chrome/devices")
def chrome_devices(request: Request):
    user = _user(request)
    return chrome_link.list_devices(None if user and _person(request).admin else user) if user else []


@app.delete("/api/chrome/devices/{device_id}")
async def remove_chrome(device_id: str, request: Request):
    user = _user(request)
    if not user or not await asyncio.to_thread(chrome_link.revoke_device, device_id, None if _person(request).admin else user):
        raise HTTPException(404, "Chrome not found")
    await chrome_link.disconnect(device_id)
    return {"ok": True}


@app.websocket("/api/chrome/connect")
async def chrome_connect(ws: WebSocket):
    """The extension dials in here; its key comes in the first message."""
    await chrome_link.serve(ws)


# ---- MCP servers (added from the Plugins page) ------------------------------

class McpServerIn(BaseModel):
    name: str
    url: str
    token: str = ""


@app.post("/api/mcp/servers")
async def add_mcp_server(body: McpServerIn):
    if not body.name.strip():
        raise HTTPException(400, "Name is required")
    try:
        s = await mcp_hub.add_server(body.name, body.url, body.token)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"id": s.id, "status": s.status, "error": s.error, "tools": len(s.tools)}


@app.delete("/api/mcp/servers/{sid}")
async def delete_mcp_server(sid: str):
    if not await mcp_hub.remove_server(sid):
        raise HTTPException(404, "Server not found (built-in servers cannot be removed)")
    return {"ok": True}


# ---- Google Drive -------------------------------------------------------------

@app.get("/api/drive")
def drive():
    s = mcp_hub.SERVERS.get(drive_sync.SERVER)
    st = drive_sync.statuses()
    return {"connected": drive_sync.connected(), "mode": s.mode if s else "off", "status": s.status if s else "off",
            "error": s.error if s else "", "share_with": drive_sync.share_email(),
            "last_sync": store.get_setting("drive_sync", None), "sync_minutes": drive_sync.SYNC_MINUTES,
            "sheets": [{**c, **{k: v for k, v in st.get(c["table"], {}).items() if k != "columns"},
                        "columns": st.get(c["table"], {}).get("columns", [])} for c in drive_sync.configs()]}


async def _drive_call(tool: str, args: dict) -> dict:
    try:
        return await mcp_hub.call(drive_sync.SERVER, tool, args)
    except ToolInputError as e:
        raise HTTPException(400, str(e)) from e


@app.get("/api/drive/sheet-picker")
async def drive_sheet_picker(request: Request):
    """Every Google Sheet in the person's own Drive plus the shared folder, newest first: the list behind the + button."""
    email = _user(request)
    google_login.CURRENT_USER.set(email)  # own-Drive reads use this person's Google access
    return await attached_sheets.picker(email)


@app.get("/api/drive/files")
async def drive_files():
    return await _drive_call("drive_list", {"limit": 500})


@app.get("/api/drive/sheets/{spreadsheet_id}")
async def drive_sheet_info(spreadsheet_id: str):
    return await _drive_call("sheet_info", {"spreadsheet_id": spreadsheet_id})


class SheetSyncIn(BaseModel):
    spreadsheet_id: str
    tab: str
    name: str
    header_row: int = 1


@app.post("/api/drive/sheets")
async def add_sheet_sync(body: SheetSyncIn):
    if not drive_sync.connected():
        raise HTTPException(400, "Google Drive is not connected")
    try:
        cfg = drive_sync.add_config(body.spreadsheet_id, body.tab, body.name, body.header_row)
        departments.refresh_grants()  # an FMS sheet's copy is closed before it is made
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return await drive_sync.sync_sheet(cfg) | {"table": cfg["table"]}


@app.delete("/api/drive/sheets/{table}")
def delete_sheet_sync(table: str):
    if not drive_sync.remove_config(table):
        raise HTTPException(404, "This sheet is not being synced")
    return {"ok": True}


@app.post("/api/drive/sync")
async def drive_sync_now():
    try:
        return await drive_sync.sync_all()
    except ToolInputError as e:
        raise HTTPException(400, str(e)) from e


# ---- bots -------------------------------------------------------------------

class BotIn(BaseModel):
    name: str
    description: str = ""
    color: str = "#6fa8dc"
    instructions: str = ""
    plugins: list[str] | None = None
    model: str = "auto"
    starters: list[str] = []


def _check_bot(body: BotIn) -> None:
    if not body.name.strip():
        raise HTTPException(400, "Bot name is required")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", body.color):
        raise HTTPException(400, "Colour must look like #RRGGBB")
    if body.model != "auto" and not catalog.find(body.model):
        raise HTTPException(400, "Model not found")


@app.get("/api/bots")
def list_bots(request: Request):
    out = store.bots()
    return out if _person(request).can("bots") else [{**b, "instructions": ""} for b in out]


@app.post("/api/bots")
def add_bot(body: BotIn):
    _check_bot(body)
    bid = _new_id()
    store.execute("INSERT INTO bots VALUES (%s,%s,%s,%s,%s,%s,%s,%s,0,%s)",
                  (bid, body.name.strip()[:40], body.description.strip()[:200], body.color, body.instructions.strip(),
                   None if body.plugins is None else json.dumps(body.plugins), body.model,
                   json.dumps([s.strip() for s in body.starters if s.strip()][:6]), time.time()))
    return store.get_bot(bid)


@app.put("/api/bots/{bid}")
def update_bot(bid: str, body: BotIn):
    _check_bot(body)
    if not store.rows("SELECT 1 FROM bots WHERE id=%s", (bid,)):
        raise HTTPException(404, "Bot not found")
    store.execute("UPDATE bots SET name=%s, description=%s, color=%s, instructions=%s, plugins=%s, model=%s, starters=%s "
                  "WHERE id=%s",
                  (body.name.strip()[:40], body.description.strip()[:200], body.color, body.instructions.strip(),
                   None if body.plugins is None else json.dumps(body.plugins), body.model,
                   json.dumps([s.strip() for s in body.starters if s.strip()][:6]), bid))
    return store.get_bot(bid)


@app.delete("/api/bots/{bid}")
def delete_bot(bid: str):
    r = store.rows("SELECT builtin FROM bots WHERE id=%s", (bid,))
    if not r:
        raise HTTPException(404, "Bot not found")
    if r[0]["builtin"]:
        raise HTTPException(400, "Built-in bots cannot be deleted (you can edit them)")
    store.execute("DELETE FROM bots WHERE id=%s", (bid,))
    return {"ok": True}


class SkillIn(BaseModel):
    name: str
    description: str = ""
    content: str = ""
    bots: list[str] | None = None  # None = every bot


def _check_skill(body: SkillIn) -> None:
    if not body.name.strip() or not body.content.strip():
        raise HTTPException(400, "A skill needs both a name and its method (text)")
    if not body.description.strip():
        raise HTTPException(400, "Add one line on when to use the skill: the AI decides from it")
    if len(body.content) > 40_000:
        raise HTTPException(400, "Skill is too long (up to 40,000 characters)")


def _skill_id(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:30] or "skill"
    sid, n = base, 2
    while store.get_skill(sid):
        sid, n = f"{base}_{n}", n + 1
    return sid


@app.get("/api/skills")
def list_skills(request: Request):
    p = _person(request)
    return [s for s in store.skills() if _skill_allowed(p, s["id"])]


@app.post("/api/skills")
def add_skill(body: SkillIn, request: Request):
    if not _person(request).can("skills", access.EDIT):
        raise HTTPException(403, access.NO_ACCESS)
    _check_skill(body)
    sid = _skill_id(body.name)
    store.execute("INSERT INTO skills VALUES (%s,%s,%s,%s,%s,0,'',1,%s)",
                  (sid, body.name.strip()[:60], body.description.strip()[:300], body.content.strip(),
                   None if body.bots is None else json.dumps(body.bots), time.time()))
    return store.get_skill(sid)


@app.put("/api/skills/{sid}")
def update_skill(sid: str, body: SkillIn, request: Request):
    _skill_edit(request, sid)
    _check_skill(body)
    if not store.get_skill(sid):
        raise HTTPException(404, "Skill not found")
    store.execute("UPDATE skills SET name=%s, description=%s, content=%s, bots=%s, edited=1, updated_at=%s WHERE id=%s",
                  (body.name.strip()[:60], body.description.strip()[:300], body.content.strip(),
                   None if body.bots is None else json.dumps(body.bots), time.time(), sid))
    return store.get_skill(sid)


@app.post("/api/skills/{sid}/reset")
def reset_skill(sid: str, request: Request):
    _skill_edit(request, sid)
    sk = store.get_skill(sid)
    if not sk or not sk["builtin"]:
        raise HTTPException(404, "Built-in skill not found")
    return store.reset_skill(sid)


@app.delete("/api/skills/{sid}")
def delete_skill(sid: str, request: Request):
    _skill_edit(request, sid)
    sk = store.get_skill(sid)
    if not sk:
        raise HTTPException(404, "Skill not found")
    if sk["builtin"]:
        raise HTTPException(400, "Built-in skills cannot be deleted (edit or restore them instead)")
    store.execute("DELETE FROM skills WHERE id=%s", (sid,))
    return {"ok": True}


@app.get("/api/outbox")
def outbox():
    return store.rows("SELECT * FROM outbox ORDER BY created_at DESC LIMIT 50")


@app.get("/api/warehouse")
def warehouse():
    return {"tables": tools.sql_list_tables({})["tables"], "as_of": datetime.now().isoformat(timespec="minutes")}
