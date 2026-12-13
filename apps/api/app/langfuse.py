"""Optional export of every agent run to Langfuse (https://langfuse.com), next to our own /logs page.

Off unless the keys are set (Render env only, never in git):
  LANGFUSE_SECRET_KEY + LANGFUSE_PROJECT_ID   (Bearer auth, as Langfuse docs show), or
  LANGFUSE_SECRET_KEY + LANGFUSE_PUBLIC_KEY   (Basic public:secret)
  LANGFUSE_HOST       default https://cloud.langfuse.com (EU); US: https://us.cloud.langfuse.com
  LANGFUSE_SEND_TEXT  default off. Off = no question, answer, tool input or error text leaves the server,
                      only names, times, tokens, cost and status. On = text is sent with emails/phones masked.
The user's email is never sent, only a short one-way hash.

A run is sent as OpenTelemetry spans (OTLP HTTP/JSON) to /api/public/otel/v1/traces, built after the run ends
from the times tracing.Trace recorded. Scores (thumbs, check flags) go to /api/public/scores.
Everything is sent from a background thread and errors are only logged: Langfuse can never slow or break an answer.
"""

import base64
import hashlib
import json
import os
import re
import threading

import requests

TRACES_PATH = "/api/public/otel/v1/traces"
SCORES_PATH = "/api/public/scores"
TIMEOUT = 10

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"\+?\d[\d \-]{8,}\d")


def _env(name: str) -> str:
    return (os.getenv(name) or "").strip()


def enabled() -> bool:
    return bool(_env("LANGFUSE_SECRET_KEY") and (_env("LANGFUSE_PROJECT_ID") or _env("LANGFUSE_PUBLIC_KEY")))


def send_text() -> bool:
    return _env("LANGFUSE_SEND_TEXT").lower() in ("1", "true", "yes", "on")


def _host() -> str:
    return (_env("LANGFUSE_HOST") or "https://cloud.langfuse.com").rstrip("/")


def trace_id(run_id: str) -> str:
    """OpenTelemetry trace ids are 32 hex characters; ours are shorter, so derive one (same run → same id)."""
    return hashlib.sha256(f"bsm-run:{run_id}".encode()).hexdigest()[:32]


def _span_id(run_id: str, part: str) -> str:
    return hashlib.sha256(f"bsm-span:{run_id}:{part}".encode()).hexdigest()[:16]


def user_hash(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()[:12] if email else ""


def mask(text: str) -> str:
    text = _EMAIL.sub("[email]", text or "")
    return _PHONE.sub(lambda m: "[phone]" if sum(c.isdigit() for c in m.group()) >= 10 else m.group(), text)


def _text(v) -> str:
    return mask(v if isinstance(v, str) else json.dumps(v, default=str, ensure_ascii=False))


def _value(v) -> dict:
    if isinstance(v, bool):
        return {"boolValue": v}
    if isinstance(v, int):
        return {"intValue": str(v)}
    if isinstance(v, float):
        return {"doubleValue": v}
    if isinstance(v, (list, tuple)):
        return {"arrayValue": {"values": [_value(x) for x in v]}}
    return {"stringValue": str(v)}


def _span(run_id: str, part: str, name: str, start: float, end: float, attrs: dict, parent: str = "",
          error: bool = False) -> dict:
    s = {"traceId": trace_id(run_id), "spanId": _span_id(run_id, part), "name": name, "kind": 1,
         "startTimeUnixNano": str(int(start * 1e9)), "endTimeUnixNano": str(int(max(end, start) * 1e9)),
         "attributes": [{"key": k, "value": _value(v)} for k, v in attrs.items() if v not in (None, "")],
         "status": {"code": 2 if error else 1}}
    if parent:
        s["parentSpanId"] = parent
    return s


def build_payload(run: dict) -> dict:
    """One OTLP request for a finished run (see tracing.Trace.export for the run dict)."""
    from .config import USD_INR
    text = send_text()
    rid, end = run["id"], run["ended"]
    failed = run["status"] in ("error", "crash")
    common = {  # Langfuse filters on these only if every span carries them
        "langfuse.trace.name": run["source"], "langfuse.session.id": run.get("conversation_id") or "",
        "langfuse.user.id": user_hash(run.get("user") or ""),
        "langfuse.trace.tags": [t for t in (run["source"], run.get("bot") or "") if t],
    }
    root = _span(rid, "root", f"bsm {run['source']}", run["started"], end, {
        **common, "langfuse.observation.type": "agent",
        "langfuse.observation.level": "ERROR" if failed else ("WARNING" if run["status"] == "stopped" else "DEFAULT"),
        "langfuse.observation.status_message": _text(run["error"]) if (text and run["error"]) else run["status"],
        "langfuse.observation.input": _text(run["question"]) if text else None,
        "langfuse.observation.output": _text(run["answer"]) if (text and run["answer"]) else None,
        "langfuse.trace.metadata.run_id": rid, "langfuse.trace.metadata.status": run["status"],
        "langfuse.trace.metadata.cost_inr": float(run.get("cost_inr") or 0),
        "langfuse.trace.metadata.flags": json.dumps([f.split(":")[0] for f in run.get("flags") or []]),
    }, error=failed)
    spans = [root]
    for i, s in enumerate(run["steps"], 1):
        usage = {"input": int(s.get("input_tokens") or 0), "output": int(s.get("output_tokens") or 0)}
        if s.get("cached_tokens"):
            usage = {"input": usage["input"], "cache_read_input_tokens": int(s["cached_tokens"]), "output": usage["output"]}
        attrs = {**common, "langfuse.observation.type": "generation",
                 "langfuse.observation.model.name": s.get("model") or "unknown"}
        if s.get("done"):
            attrs["langfuse.observation.usage_details"] = json.dumps(usage)
            attrs["langfuse.observation.cost_details"] = json.dumps({"total": round(float(s.get("cost_inr") or 0) / USD_INR, 8)})
            attrs["langfuse.observation.metadata.cost_inr"] = float(s.get("cost_inr") or 0)
        else:
            attrs["langfuse.observation.level"] = "WARNING"
            attrs["langfuse.observation.status_message"] = "no reply from model"
        spans.append(_span(rid, f"step{i}", f"llm step {i}", s["start"], s["end"], attrs, root["spanId"]))
    for i, t in enumerate(run["tools"], 1):
        bad = t.get("ok") is False
        spans.append(_span(rid, f"tool{i}", t.get("name") or "tool", t["start"], t["end"], {
            **common, "langfuse.observation.type": "tool",
            "langfuse.observation.level": "ERROR" if bad else ("WARNING" if t.get("ok") is None else "DEFAULT"),
            "langfuse.observation.status_message": (_text(t.get("error")) if (text and bad) else
                                                    ("error" if bad else ("ok" if t.get("ok") else "no result"))),
            "langfuse.observation.input": _text(t.get("input")) if text else None,
            "langfuse.observation.metadata.rows": t.get("rows"),
        }, root["spanId"], error=bad))
    return {"resourceSpans": [{
        "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "bsm-ai"}}]},
        "scopeSpans": [{"scope": {"name": "bsm-ai"}, "spans": spans}]}]}


def run_scores(run: dict) -> list[dict]:
    """Our automatic check flags as Langfuse scores (only for finished answers)."""
    if run["status"] != "ok":
        return []
    tid, rid = trace_id(run["id"]), run["id"]
    flags = run.get("flags") or []
    out = [{"id": f"flags-{rid}", "traceId": tid, "name": "flags", "value": len(flags), "dataType": "NUMERIC"}]
    for f in flags:
        name = f.split(":")[0].strip()
        s = {"id": f"flag-{name}-{rid}", "traceId": tid, "name": f"flag_{name}", "value": 1, "dataType": "BOOLEAN"}
        if send_text() and ":" in f:
            s["comment"] = mask(f.split(":", 1)[1].strip())[:500]
        out.append(s)
    return out


def thumbs_score(run_id: str, rating: int, note: str = "") -> dict:
    s = {"traceId": trace_id(run_id), "name": "thumbs", "value": rating, "dataType": "NUMERIC", "id": f"thumbs-{run_id}"}
    if note and send_text():
        s["comment"] = mask(note)[:500]
    return s


def _headers() -> dict:
    secret = _env("LANGFUSE_SECRET_KEY")
    h = {"Content-Type": "application/json", "x-langfuse-ingestion-version": "4"}
    if _env("LANGFUSE_PROJECT_ID"):
        h["Authorization"] = f"Bearer {secret}"
        h["langfuse-project-id"] = _env("LANGFUSE_PROJECT_ID")
    else:
        h["Authorization"] = "Basic " + base64.b64encode(f"{_env('LANGFUSE_PUBLIC_KEY')}:{secret}".encode()).decode()
    return h


def _post(path: str, body) -> None:
    try:
        r = requests.post(_host() + path, data=json.dumps(body, default=str, ensure_ascii=False),
                          headers=_headers(), timeout=TIMEOUT)
        if r.status_code >= 300:
            print(f"LANGFUSE-FAIL {path} HTTP {r.status_code}: {r.text[:200]}", flush=True)
    except Exception as e:  # never let Langfuse break anything
        print(f"LANGFUSE-FAIL {path}: {type(e).__name__}: {str(e)[:200]}", flush=True)


def _background(fn, *args) -> None:
    def job():
        try:
            fn(*args)
        except Exception as e:
            print(f"LANGFUSE-FAIL build: {type(e).__name__}: {str(e)[:200]}", flush=True)
    threading.Thread(target=job, daemon=True).start()


def send_run(run: dict) -> None:
    if enabled():
        _background(lambda: _post(TRACES_PATH, build_payload(run)))


def send_scores(scores: list[dict]) -> None:
    if enabled() and scores:
        _background(_post, SCORES_PATH, scores)
