"""Langfuse export: off without keys, no company text by default, never breaks an answer."""

import base64
import json

import pytest

from app import langfuse, tracing

QUESTION = "Ramesh Traders ka outstanding kitna hai? call 9876543210"
ANSWER = "Ramesh Traders ka bakaya ₹4,45,000 hai."


def _keys(monkeypatch, project=True):
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test")
    if project:
        monkeypatch.setenv("LANGFUSE_PROJECT_ID", "proj-1")
    else:
        monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-lf-test")


def _events():
    return [
        {"type": "route", "intent": "data", "complex": False, "router": "rules", "model_label": "Groq Llama"},
        {"type": "step_start", "step": 1, "model": "Groq Llama"},
        {"type": "llm", "step": 1, "model": "Groq Llama", "input_tokens": 1200, "cached_tokens": 0,
         "output_tokens": 80, "cost_inr": 0.5},
        {"type": "tool_call", "step": 1, "id": "c1", "name": "sql_query", "input": {"sql": "SELECT 'Ramesh Traders'"}},
        {"type": "tool_result", "id": "c1", "ok": True, "result": {"rows": [[445000]]}, "rows": 1, "ms": 40},
        {"type": "tool_call", "step": 1, "id": "c2", "name": "wa_send", "input": {"to": "9876543210"}},
        {"type": "step_start", "step": 2, "model": "Groq Llama"},
        {"type": "llm", "step": 2, "model": "Groq Llama", "input_tokens": 1500, "cached_tokens": 200,
         "output_tokens": 60, "cost_inr": 0.25},
        {"type": "answer", "text": ANSWER},
        {"type": "done", "steps": 2, "seconds": 3.2, "cost_inr": 0.75, "models": ["Groq Llama"]},
    ]


def _run(email="owner@bhaskarsilkmills.in"):
    t = tracing.Trace("chat", "conv1", email, "fms", QUESTION)
    for ev in _events():
        t.see(ev)
    return t


def _spans(payload):
    return payload["resourceSpans"][0]["scopeSpans"][0]["spans"]


def _attrs(span):
    out = {}
    for a in span["attributes"]:
        v = a["value"]
        out[a["key"]] = v.get("stringValue", v.get("intValue", v.get("doubleValue", v.get("boolValue", v.get("arrayValue")))))
    return out


def test_disabled_without_keys(monkeypatch):
    for k in ("LANGFUSE_SECRET_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_PROJECT_ID"):
        monkeypatch.delenv(k, raising=False)
    assert not langfuse.enabled()
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-lf-test")  # secret alone is not enough
    assert not langfuse.enabled()
    called = []
    monkeypatch.setattr(langfuse.requests, "post", lambda *a, **k: called.append(a))
    langfuse.send_run(_run().export())
    langfuse.send_scores([{"traceId": "x", "name": "thumbs", "value": 1, "dataType": "NUMERIC"}])
    assert called == []


def test_trace_id_is_32_hex_and_stable():
    a = langfuse.trace_id("abc123def456")
    assert len(a) == 32 and int(a, 16) >= 0
    assert a == langfuse.trace_id("abc123def456") != langfuse.trace_id("other")


def test_mask_hides_email_and_phone():
    s = langfuse.mask("mail ram@x.in ya +91 98765 43210 pe, order 12345")
    assert "ram@x.in" not in s and "98765" not in s and "[email]" in s and "[phone]" in s
    assert "12345" in s  # short numbers (amounts, order no) stay


def test_trace_export_from_events():
    run = _run().export()
    assert [s["model"] for s in run["steps"]] == ["Groq Llama", "Groq Llama"]
    assert run["steps"][1]["input_tokens"] == 1500 and run["steps"][1]["cached_tokens"] == 200
    assert [t["name"] for t in run["tools"]] == ["sql_query", "wa_send"]
    for x in run["steps"] + run["tools"]:
        assert x["start"] <= x["end"]
    assert run["tools"][1]["ok"] is None  # no result came back; still ends at run end


def test_payload_has_root_generations_and_tools(monkeypatch):
    _keys(monkeypatch)
    run = _run().export()
    spans = _spans(langfuse.build_payload(run))
    assert len(spans) == 1 + 2 + 2
    root = spans[0]
    tid = langfuse.trace_id(run["id"])
    assert all(s["traceId"] == tid for s in spans)
    assert all(s["parentSpanId"] == root["spanId"] for s in spans[1:])
    gens = [s for s in spans if _attrs(s).get("langfuse.observation.type") == "generation"]
    tools = [s for s in spans if _attrs(s).get("langfuse.observation.type") == "tool"]
    assert len(gens) == 2 and len(tools) == 2
    g = _attrs(gens[1])
    assert g["langfuse.observation.model.name"] == "Groq Llama"
    assert json.loads(g["langfuse.observation.usage_details"]) == {"input": 1500, "cache_read_input_tokens": 200,
                                                                   "output": 60}
    assert json.loads(g["langfuse.observation.cost_details"])["total"] > 0
    ra = _attrs(root)
    assert ra["langfuse.trace.name"] == "chat" and ra["langfuse.user.id"] != "owner@bhaskarsilkmills.in"
    assert len(ra["langfuse.user.id"]) == 12
    assert ra["langfuse.session.id"] == "conv1"
    for s in spans:
        assert int(s["startTimeUnixNano"]) <= int(s["endTimeUnixNano"])


def test_payload_without_text_has_no_question_or_answer(monkeypatch):
    _keys(monkeypatch)
    monkeypatch.delenv("LANGFUSE_SEND_TEXT", raising=False)
    t = _run()
    t.see({"type": "error", "message": "Ramesh Traders table locked"})
    text = json.dumps(langfuse.build_payload(t.export()), ensure_ascii=False)
    for secret in ("Ramesh", "outstanding", "bakaya", "9876543210", "owner@bhaskarsilkmills.in", "SELECT"):
        assert secret not in text


def test_payload_with_text_masks(monkeypatch):
    _keys(monkeypatch)
    monkeypatch.setenv("LANGFUSE_SEND_TEXT", "1")
    text = json.dumps(langfuse.build_payload(_run().export()), ensure_ascii=False)
    assert "Ramesh Traders" in text and "bakaya" in text and "SELECT" in text
    assert "9876543210" not in text and "owner@bhaskarsilkmills.in" not in text


def test_crash_run_is_sent_as_error(monkeypatch):
    _keys(monkeypatch)
    t = tracing.Trace("chat", "conv1", "", None, QUESTION)
    t.see({"type": "step_start", "step": 1, "model": "Groq Llama"})
    t.crash(RuntimeError("boom"))
    spans = _spans(langfuse.build_payload(t.export()))
    root = _attrs(spans[0])
    assert root["langfuse.observation.level"] == "ERROR"
    assert "langfuse.user.id" not in root
    assert len(spans) == 2  # the started step still shows, ended at run end


def test_auth_headers_bearer_and_basic(monkeypatch):
    _keys(monkeypatch)
    h = langfuse._headers()
    assert h["Authorization"] == "Bearer sk-lf-test" and h["langfuse-project-id"] == "proj-1"
    assert h["x-langfuse-ingestion-version"] == "4"
    monkeypatch.delenv("LANGFUSE_PROJECT_ID")
    _keys(monkeypatch, project=False)
    h = langfuse._headers()
    assert h["Authorization"] == "Basic " + base64.b64encode(b"pk-lf-test:sk-lf-test").decode()
    assert "langfuse-project-id" not in h


def test_post_goes_to_host_and_failure_is_swallowed(monkeypatch, capsys):
    _keys(monkeypatch)
    monkeypatch.setenv("LANGFUSE_HOST", "https://us.cloud.langfuse.com/")
    seen = {}

    def fake_post(url, data=None, headers=None, timeout=None):
        seen.update(url=url, timeout=timeout, body=json.loads(data))
        raise ConnectionError("down")

    monkeypatch.setattr(langfuse.requests, "post", fake_post)
    langfuse._post("/api/public/otel/v1/traces", {"resourceSpans": []})
    assert seen["url"] == "https://us.cloud.langfuse.com/api/public/otel/v1/traces"
    assert seen["timeout"] == 10
    assert "LANGFUSE-FAIL" in capsys.readouterr().out


def test_finish_sends_run_and_flag_scores(monkeypatch):
    _keys(monkeypatch)
    sent, scores = [], []
    monkeypatch.setattr(langfuse, "send_run", lambda run: sent.append(run))
    monkeypatch.setattr(langfuse, "send_scores", lambda s: scores.extend(s))
    monkeypatch.setattr(tracing.store, "execute", lambda *a, **k: None)
    t = _run()
    t.finish("m1")
    assert sent and sent[0]["id"] == t.id
    names = {s["name"] for s in scores}
    assert "flags" in names
    assert all(s["traceId"] == langfuse.trace_id(t.id) for s in scores)


@pytest.mark.db
def test_feedback_sends_thumbs_score(client, monkeypatch):
    from app import store
    _keys(monkeypatch)
    scores = []
    monkeypatch.setattr(langfuse, "send_scores", lambda s: scores.extend(s))
    conv, _ = store.ensure_conversation(None, "q", None, "")
    store.execute("INSERT INTO messages (id, conversation_id, role, content, created_at) VALUES ('lfmsg1', %s, 'assistant', 'a', 0)", (conv,))
    store.execute("INSERT INTO runs (id, ts, source, message_id, status, flags) VALUES "
                  "('lfrun1', 0, 'chat', 'lfmsg1', 'ok', '[]') ON CONFLICT (id) DO NOTHING")
    try:
        token = client.post("/api/login", json={"password": "test-password"}).json()["token"]
        r = client.post("/api/messages/lfmsg1/feedback", json={"rating": -1, "note": "galat total"},
                        headers={"authorization": "Bearer " + token})
        assert r.status_code == 200
        # only this one: a trace of an earlier test may still be sending its own scores from its thread
        assert [s for s in scores if s["name"] == "thumbs"] == [{"traceId": langfuse.trace_id("lfrun1"), "name": "thumbs", "value": -1,
                           "dataType": "NUMERIC", "id": "thumbs-lfrun1"}]
    finally:
        store.execute("DELETE FROM feedback WHERE message_id = 'lfmsg1'")
        store.execute("DELETE FROM messages WHERE id = 'lfmsg1'")
        store.execute("DELETE FROM runs WHERE id = 'lfrun1'")
