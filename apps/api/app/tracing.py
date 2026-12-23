"""Run log: one row per question the agent handles (chat, scheduled report or eval).

What is kept: who asked, the question, the answer, which model, every tool call (name, input,
ok/error, time, rows), time, cost, and the automatic warning flags from checks.py. Tool *results*
are not kept (they can be large and hold company data); they are only used for the number check.
Rows older than RUN_LOG_DAYS are deleted. Read by people with the "logs" module.
"""

import json
import os
import random
import time
import traceback
import uuid

from . import checks, langfuse, store

KEEP_DAYS = int(os.getenv("RUN_LOG_DAYS", "90"))
SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, ts DOUBLE PRECISION, source TEXT, conversation_id TEXT,
    message_id TEXT, user_email TEXT, bot TEXT, question TEXT, answer TEXT, status TEXT, error TEXT, models TEXT,
    route TEXT, tools TEXT, flags TEXT, steps INTEGER, seconds DOUBLE PRECISION, cost_inr DOUBLE PRECISION,
    rows_read INTEGER);
CREATE INDEX IF NOT EXISTS runs_ts_idx ON runs (ts);
CREATE INDEX IF NOT EXISTS runs_msg_idx ON runs (message_id);
"""


def init() -> None:
    store.execute(SCHEMA)


def _short(v, n: int = 300) -> str:
    s = v if isinstance(v, str) else json.dumps(v, default=str, ensure_ascii=False)
    return s if len(s) <= n else s[: n - 1] + "…"


class Trace:
    """Watches the agent's events and writes one run row when the run ends."""

    def __init__(self, source: str, conversation_id: str, user_email: str, bot: str | None, question: str):
        self.id = uuid.uuid4().hex[:12]
        self.started = time.time()
        self.source, self.conv, self.user, self.bot, self.question = source, conversation_id, user_email, bot, question
        self.answer, self.error, self.status = "", "", "stopped"
        self.models: list[str] = []
        self.route: dict = {}
        self.tools: list[dict] = []
        self._by_call: dict[str, dict] = {}
        self._outputs: list = []
        self.done: dict = {}
        self.message_id = ""
        self.has_files = False  # the chat has photos or files a person added (chat_files.py)
        self._written = False
        self.ended = 0.0
        self._steps: list[dict] = []  # per model call: model, start/end time, tokens, cost (for Langfuse)
        self._times: dict[str, list[float]] = {}  # tool call id -> [start, end]

    def see(self, ev: dict) -> None:
        t = ev.get("type")
        now = time.time()
        if t == "step_start":
            self._steps.append({"model": ev.get("model"), "start": now, "end": None, "done": False})
        elif t == "llm":
            if not self._steps or self._steps[-1]["done"]:
                self._steps.append({"start": now})
            self._steps[-1].update(model=ev.get("model"), end=now, done=True, input_tokens=ev.get("input_tokens"),
                                   cached_tokens=ev.get("cached_tokens"), output_tokens=ev.get("output_tokens"),
                                   cost_inr=ev.get("cost_inr"))
        if t == "route":
            self.route = {k: ev.get(k) for k in ("intent", "complex", "router", "reason")}
            if ev.get("model_label") and ev["model_label"] not in self.models:
                self.models.append(ev["model_label"])
        elif t == "tool_call":
            row = {"name": ev.get("name"), "input": _short(ev.get("input"), 300), "ok": None, "ms": None}
            self.tools.append(row)
            self._by_call[ev.get("id", "")] = row
            self._times[str(id(row))] = [now, 0.0]
        elif t == "tool_result":
            row = self._by_call.get(ev.get("id", ""))
            if row is not None:
                self._times[str(id(row))][1] = now
                row.update(ok=bool(ev.get("ok")), ms=ev.get("ms"), rows=ev.get("rows"))
                if not ev.get("ok"):
                    row["error"] = _short(ev.get("error", ""), 300)
            if ev.get("ok") and "result" in ev:
                self._outputs.append(ev["result"])
        elif t == "answer":
            self.answer = ev.get("text", "")
        elif t == "error":
            self.error, self.status = ev.get("message", ""), "error"
        elif t == "done":
            self.done = ev
            for m in ev.get("models") or []:
                if m not in self.models:
                    self.models.append(m)
            if self.status != "error":
                self.status = "ok"

    def crash(self, exc: BaseException) -> None:
        self.status = "crash"
        self.error = "".join(traceback.format_exception_only(type(exc), exc)).strip()[:500]
        print(f"RUN-CRASH {self.id}\n" + "".join(traceback.format_exception(exc))[-4000:], flush=True)

    def flags(self) -> list[str]:
        if self.status not in ("ok",):
            return []
        errors = sum(1 for t in self.tools if t.get("ok") is False)
        found = checks.flags(self.answer, self._outputs, self.question, errors)
        # Numbers read from the person's own photo or file are in no tool result, so that check says nothing here.
        return [f for f in found if not (self.has_files and f.startswith("numbers_not_in_data"))]

    def export(self, flags: list[str] | None = None) -> dict:
        """The run with step and tool times, for langfuse.build_payload."""
        end = self.ended or time.time()
        steps = [{**s, "start": s["start"], "end": s.get("end") or end} for s in self._steps]
        tools = []
        for row in self.tools:
            start, stop = self._times.get(str(id(row)), [end, 0.0])
            tools.append({**row, "start": start, "end": stop or end})
        return {"id": self.id, "source": self.source, "conversation_id": self.conv, "user": self.user,
                "bot": self.bot or "", "question": self.question, "answer": self.answer, "status": self.status,
                "error": self.error, "started": self.started, "ended": end, "steps": steps, "tools": tools,
                "flags": self.flags() if flags is None else flags, "cost_inr": float(self.done.get("cost_inr") or 0)}

    def finish(self, message_id: str = "") -> dict:
        if self._written:
            return {}
        self._written = True
        self.ended = time.time()
        self.message_id = message_id or self.message_id
        flags = self.flags()
        row = {
            "id": self.id, "ts": self.started, "source": self.source, "conversation_id": self.conv,
            "message_id": self.message_id, "user_email": self.user, "bot": self.bot or "",
            "question": self.question[:2000], "answer": self.answer[:6000], "status": self.status,
            "error": self.error, "models": json.dumps(self.models), "route": json.dumps(self.route),
            "tools": json.dumps(self.tools, ensure_ascii=False), "flags": json.dumps(flags, ensure_ascii=False),
            "steps": int(self.done.get("steps") or 0), "seconds": float(self.done.get("seconds") or round(time.time() - self.started, 1)),
            "cost_inr": float(self.done.get("cost_inr") or 0), "rows_read": int(self.done.get("rows_read") or 0),
        }
        try:
            store.execute(
                "INSERT INTO runs VALUES (%(id)s,%(ts)s,%(source)s,%(conversation_id)s,%(message_id)s,%(user_email)s,"
                "%(bot)s,%(question)s,%(answer)s,%(status)s,%(error)s,%(models)s,%(route)s,%(tools)s,%(flags)s,"
                "%(steps)s,%(seconds)s,%(cost_inr)s,%(rows_read)s) ON CONFLICT (id) DO NOTHING", row)
            if random.random() < 0.02:
                store.execute("DELETE FROM runs WHERE ts < %s", (time.time() - KEEP_DAYS * 86400,))
        except Exception as e:  # the log must never break an answer
            print(f"RUN-LOG-FAIL {self.id}: {e}", flush=True)
        # One line per run in the server log (Render Logs), without the question or answer text.
        print("RUN " + json.dumps({
            "id": self.id, "source": self.source, "status": self.status, "models": self.models,
            "tools": [f"{t['name']}:{'ok' if t.get('ok') else 'fail'}" for t in self.tools],
            "seconds": row["seconds"], "cost_inr": row["cost_inr"], "flags": json.loads(row["flags"]),
            "error": self.error[:200]}, ensure_ascii=False), flush=True)
        if langfuse.enabled():
            try:
                run = self.export(flags)
                langfuse.send_run(run)
                langfuse.send_scores(langfuse.run_scores(run))
            except Exception as e:  # Langfuse must never break an answer
                print(f"LANGFUSE-FAIL {self.id}: {e}", flush=True)
        return row


# ---- reading the log -------------------------------------------------------------

def _row(r: dict) -> dict:
    out = dict(r)
    for k in ("models", "route", "tools", "flags"):
        try:
            out[k] = json.loads(r.get(k) or "null")
        except ValueError:
            out[k] = None
    return out


def list_runs(status: str = "", flagged: bool = False, source: str = "", rating: str = "", limit: int = 100) -> list[dict]:
    where, params = ["TRUE"], []
    if status:
        where.append("r.status = %s")
        params.append(status)
    if flagged:
        where.append("r.flags <> '[]'")
    if source:
        where.append("r.source = %s")
        params.append(source)
    if rating == "down":
        where.append("f.rating < 0")
    params.append(max(1, min(limit, 500)))
    rows = store.rows(
        "SELECT r.id, r.ts, r.source, r.user_email, r.bot, r.question, r.status, r.error, r.models, r.flags, r.steps, "
        "r.seconds, r.cost_inr, r.tools, f.rating, f.note AS feedback_note FROM runs r "
        "LEFT JOIN feedback f ON f.message_id = r.message_id AND r.message_id <> '' "
        f"WHERE {' AND '.join(where)} ORDER BY r.ts DESC LIMIT %s", tuple(params))
    out = []
    for r in rows:
        x = _row(r)
        x["tool_count"] = len(x.pop("tools") or [])
        out.append(x)
    return out


def get_run(run_id: str) -> dict | None:
    rows = store.rows("SELECT r.*, f.rating, f.note AS feedback_note FROM runs r LEFT JOIN feedback f "
                      "ON f.message_id = r.message_id AND r.message_id <> '' WHERE r.id = %s", (run_id,))
    return _row(rows[0]) if rows else None


def summary(days: int = 7) -> dict:
    since = time.time() - days * 86400
    r = store.rows(
        "SELECT COUNT(*) AS runs, "
        "COUNT(*) FILTER (WHERE status = 'ok') AS ok, "
        "COUNT(*) FILTER (WHERE status IN ('error','crash')) AS failed, "
        "COUNT(*) FILTER (WHERE status = 'stopped') AS stopped, "
        "COUNT(*) FILTER (WHERE flags <> '[]') AS flagged, "
        "COALESCE(AVG(seconds) FILTER (WHERE status = 'ok'), 0) AS avg_seconds, "
        "COALESCE(PERCENTILE_CONT(0.9) WITHIN GROUP (ORDER BY seconds) FILTER (WHERE status = 'ok'), 0) AS p90_seconds, "
        "COALESCE(SUM(cost_inr), 0) AS cost_inr FROM runs WHERE ts >= %s AND source <> 'eval'", (since,))[0]
    down = store.rows("SELECT COUNT(*) AS n FROM runs r JOIN feedback f ON f.message_id = r.message_id "
                      "WHERE r.ts >= %s AND f.rating < 0", (since,))[0]["n"]
    return {**{k: (float(v) if k in ("avg_seconds", "p90_seconds", "cost_inr") else int(v)) for k, v in r.items()},
            "thumbs_down": int(down), "days": days}


def feedback_cases() -> list[dict]:
    """Thumbs-down answers as draft eval cases: someone fills in what the right answer must contain."""
    rows = store.rows(
        "SELECT r.id, r.ts, r.question, r.answer, r.bot, f.note FROM runs r JOIN feedback f ON f.message_id = r.message_id "
        "WHERE f.rating < 0 ORDER BY r.ts DESC LIMIT 200")
    return [{
        "id": f"feedback-{r['id']}",
        "question": r["question"],
        "bot": r["bot"] or None,
        "expect": {"not_gave_up": True, "no_made_up_numbers": True, "hinglish": True,
                   "answer_has": [], "_todo": "Write what a correct answer must contain in answer_has."},
        "_bad_answer": (r["answer"] or "")[:600],
        "_user_note": r["note"] or "",
    } for r in rows]
