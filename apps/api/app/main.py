"""HTTP API for the web app (and later WhatsApp webhook + scheduler)."""

import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from zoneinfo import ZoneInfo

import asyncio

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
import psycopg
from pydantic import BaseModel

from . import auth, catalog, db, orchestrator, rag, seed, store, tools
from .config import APP_TZ, COMPANY_NAME, CORS_ORIGINS, MONTHLY_BUDGET_INR, TOTAL_BUDGET_INR, USD_INR


log = logging.getLogger("bsm")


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
    rag.init()
    db.setup_reader_role()
    embed_task = asyncio.create_task(asyncio.to_thread(_embed_docs))
    yield
    embed_task.cancel()
    db.close()


app = FastAPI(title="BSM AI Business Agent", lifespan=lifespan)


@app.middleware("http")
async def require_login(request: Request, call_next):
    if not auth.request_allowed(request.url.path, request.method, request.headers.get("authorization")):
        return JSONResponse({"detail": "Login chahiye"}, status_code=401)
    return await call_next(request)


# Added last so it wraps the login check: 401 replies still carry CORS headers.
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


# ---- health / overview ----------------------------------------------------

@app.get("/api/health")
def health():
    live = [m for m in catalog.all_models() if m["has_key"] and m["provider"] != "demo"]
    return {"ok": True, "company": COMPANY_NAME, "demo_mode": not live, "auth_required": auth.enabled(),
            "database": "postgres"}


class LoginIn(BaseModel):
    password: str


@app.post("/api/login")
async def login(body: LoginIn):
    if not auth.enabled():
        return {"token": "", "expires": 0}
    if not auth.check_password(body.password):
        await asyncio.sleep(1)  # slow down guessing
        raise HTTPException(401, "Password galat hai")
    token, exp = auth.make_token()
    return {"token": token, "expires": exp}


# ---- chat -----------------------------------------------------------------

class ChatIn(BaseModel):
    message: str
    conversation_id: str | None = None
    model: str = "auto"


@app.post("/api/chat")
async def chat(body: ChatIn):
    text = body.message.strip()
    if not text:
        raise HTTPException(400, "Message khaali hai")
    conv_id = store.ensure_conversation(body.conversation_id, text)
    store.add_message(conv_id, "user", text)

    async def events():
        steps: list[dict] = []
        answer, done = "", {}
        yield _sse({"type": "conversation", "conversation_id": conv_id})
        try:
            async for ev in orchestrator.run(conv_id, text, body.model):
                if ev["type"] == "answer":
                    answer = ev["text"]
                elif ev["type"] == "done":
                    done = ev
                elif ev["type"] == "error":
                    answer = ev["message"]
                else:
                    steps.append(ev)
                if ev["type"] == "done":
                    mid = store.add_message(conv_id, "assistant", answer, {"steps": steps, "summary": done})
                    ev = {**ev, "message_id": mid}
                yield _sse(ev)
        finally:
            if answer and not done:
                store.add_message(conv_id, "assistant", answer, {"steps": steps, "error": True})

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _sse(ev: dict) -> str:
    return f"data: {json.dumps(ev, default=str, ensure_ascii=False)}\n\n"


class ApprovalIn(BaseModel):
    decision: str  # approve | reject
    input: dict | None = None


@app.post("/api/approvals/{approval_id}")
def approve(approval_id: str, body: ApprovalIn):
    if body.decision not in {"approve", "reject"}:
        raise HTTPException(400, "decision 'approve' ya 'reject' hona chahiye")
    if not orchestrator.resolve_approval(approval_id, body.decision, body.input):
        raise HTTPException(404, "Ye approval ab pending nahi hai")
    return {"ok": True}


@app.get("/api/conversations")
def conversations():
    return store.rows("SELECT * FROM conversations ORDER BY updated_at DESC LIMIT 50")


@app.get("/api/conversations/{conv_id}")
def conversation(conv_id: str):
    msgs = store.rows("SELECT * FROM messages WHERE conversation_id=%s ORDER BY created_at", (conv_id,))
    for m in msgs:
        m["meta"] = json.loads(m["meta"] or "{}")
    return {"id": conv_id, "messages": msgs}


@app.delete("/api/conversations/{conv_id}")
def delete_conversation(conv_id: str):
    store.execute("DELETE FROM messages WHERE conversation_id=%s", (conv_id,))
    store.execute("DELETE FROM conversations WHERE id=%s", (conv_id,))
    orchestrator.HISTORY.pop(conv_id, None)
    return {"ok": True}


class FeedbackIn(BaseModel):
    rating: int  # 1 or -1
    note: str = ""


@app.post("/api/messages/{message_id}/feedback")
def feedback(message_id: str, body: FeedbackIn):
    store.execute("INSERT INTO feedback VALUES (%s,%s,%s,%s) ON CONFLICT (message_id) DO UPDATE "
                  "SET rating = EXCLUDED.rating, note = EXCLUDED.note, created_at = EXCLUDED.created_at",
                  (message_id, body.rating, body.note, time.time()))
    return {"ok": True}


# ---- models & routing -----------------------------------------------------

@app.get("/api/models")
def models():
    disabled = set(store.disabled_models())
    since = time.time() - 30 * 86400
    usage = {r["model"]: r for r in store.rows(
        "SELECT model, COUNT(*) AS calls, SUM(input_tokens) AS input_tokens, SUM(output_tokens) AS output_tokens, "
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
        raise HTTPException(404, "Model nahi mila")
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

@app.get("/api/usage")
def usage():
    total = store.rows("SELECT COALESCE(SUM(cost_inr),0) AS s, COUNT(*) AS calls FROM usage")[0]
    by_model = store.rows("SELECT model, provider, COUNT(*) AS calls, SUM(cost_inr) AS cost_inr, "
                          "SUM(input_tokens) AS input_tokens, SUM(output_tokens) AS output_tokens "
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
        "by_model": by_model, "by_purpose": by_purpose, "days": days,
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
        raise HTTPException(400, "Text khaali hai")
    store.execute("INSERT INTO memory VALUES (%s,%s,%s)", (_new_id(), body.text.strip(), time.time()))
    return {"ok": True}


@app.delete("/api/memory/{mem_id}")
def delete_memory(mem_id: str):
    store.execute("DELETE FROM memory WHERE id=%s", (mem_id,))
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
def artifacts():
    out = store.rows("SELECT * FROM artifacts ORDER BY created_at DESC")
    for a in out:
        a["columns"], a["rows"] = json.loads(a["columns"]), json.loads(a["rows"])
    return out


@app.post("/api/artifacts")
def add_artifact(body: ArtifactIn):
    store.execute("INSERT INTO artifacts VALUES (%s,%s,%s,%s,%s,%s)",
                  (_new_id(), body.title, json.dumps(body.columns), json.dumps(body.rows, default=str), body.sql, time.time()))
    return {"ok": True}


@app.delete("/api/artifacts/{aid}")
def delete_artifact(aid: str):
    store.execute("DELETE FROM artifacts WHERE id=%s", (aid,))
    return {"ok": True}


# ---- reports & alerts, business watch -------------------------------------

class ReportIn(BaseModel):
    name: str
    question: str
    schedule: str
    channel: str
    enabled: bool = True


@app.get("/api/reports")
def reports():
    return store.rows("SELECT * FROM reports ORDER BY name")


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
async def run_report(rid: str):
    r = store.rows("SELECT * FROM reports WHERE id=%s", (rid,))
    if not r:
        raise HTTPException(404, "Report nahi mili")
    conv_id = store.ensure_conversation(None, f"[Report] {r[0]['name']}")
    answer, summary = "", {}
    async for ev in orchestrator.run(conv_id, r[0]["question"], "auto"):
        if ev["type"] == "approval_required":  # scheduled runs never take write actions
            orchestrator.resolve_approval(ev["approval_id"], "reject")
        elif ev["type"] in ("answer", "error"):
            answer = ev.get("text") or ev.get("message", "")
        elif ev["type"] == "done":
            summary = ev
    store.execute("UPDATE reports SET last_run=%s, last_result=%s WHERE id=%s", (time.time(), answer, rid))
    return {"answer": answer, "summary": summary}


class WatchIn(BaseModel):
    name: str
    sql: str
    op: str
    threshold: float
    channel: str


@app.get("/api/watches")
def watches():
    return store.rows("SELECT * FROM watches ORDER BY name")


@app.post("/api/watches")
def add_watch(body: WatchIn):
    if body.op not in {">", "<", ">=", "<="}:
        raise HTTPException(400, "op >, <, >= ya <= hona chahiye")
    store.execute("INSERT INTO watches VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                  (_new_id(), body.name, body.sql, body.op, body.threshold, body.channel, 1, None, None))
    return {"ok": True}


@app.delete("/api/watches/{wid}")
def delete_watch(wid: str):
    store.execute("DELETE FROM watches WHERE id=%s", (wid,))
    return {"ok": True}


@app.post("/api/watches/check")
def check_watches():
    out = []
    for w in store.rows("SELECT * FROM watches WHERE enabled=1"):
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
def plugins():
    out = store.rows("SELECT * FROM plugins ORDER BY enabled DESC, name")
    for p in out:
        p["tools"], p["needs_approval"] = json.loads(p["tools"]), json.loads(p["needs_approval"])
        p.pop("settings", None)  # settings (keys/tokens) never leave the server
    return out


@app.patch("/api/plugins/{pid}")
def toggle_plugin(pid: str, body: ModelToggle):
    p = store.rows("SELECT status FROM plugins WHERE id=%s", (pid,))
    if not p:
        raise HTTPException(404, "Plugin nahi mila")
    if body.enabled and p[0]["status"] == "not_connected":
        raise HTTPException(400, "Pehle plugin connect karo (abhi ye connector bana nahi hai)")
    store.execute("UPDATE plugins SET enabled=%s WHERE id=%s", (int(body.enabled), pid))
    return {"ok": True}


@app.get("/api/outbox")
def outbox():
    return store.rows("SELECT * FROM outbox ORDER BY created_at DESC LIMIT 50")


@app.get("/api/warehouse")
def warehouse():
    return {"tables": tools.sql_list_tables({})["tables"], "as_of": datetime.now().isoformat(timespec="minutes")}
