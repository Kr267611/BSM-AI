"""The answer shows while it is written: pieces come out as `answer_delta`, the finished `answer` stays the truth."""

import asyncio
import json

import anthropic
import httpx2
import pytest

from app import orchestrator, router, store, tools
from app.llm import live
from app.llm.anthropic_provider import AnthropicProvider, without_declined
from app.llm.base import LLMError, LLMResult, Usage
from test_fallback import A, B, reply


# ---- live.pieces: runs a model call and hands out what it writes ----------------------------------------------

async def collect(ask, idle=5.0, total=5.0):
    return [x async for x in live.pieces(ask, idle, total)]


def test_pieces_come_out_joined_and_the_result_is_last():
    async def ask(on_text):
        on_text("Kul ")
        on_text("")  # a sign of life, no words
        on_text("₹500")
        await asyncio.sleep(live.EVERY * 3)
        on_text(" hai")
        return "full result"

    out = asyncio.run(collect(ask))
    assert out[-1] == ("result", "full result")
    assert "".join(v for k, v in out if k == "text") == "Kul ₹500 hai"
    assert len(out) == 3  # the first two pieces were joined into one
    assert all(v for _, v in out)


def test_the_time_limit_counts_from_the_last_sign_of_life():
    async def slow_but_alive(on_text):
        for _ in range(6):
            await asyncio.sleep(0.05)
            on_text("")
        return "ok"

    assert asyncio.run(collect(slow_but_alive, idle=0.15))[-1] == ("result", "ok")

    async def hangs(on_text):
        on_text("a")
        await asyncio.sleep(30)

    with pytest.raises(asyncio.TimeoutError):
        asyncio.run(collect(hangs, idle=0.1))
    with pytest.raises(asyncio.TimeoutError):  # alive, but over the limit for the whole question
        asyncio.run(collect(slow_but_alive, idle=1, total=0.12))


def test_stopping_ends_the_model_call():
    ended = []

    async def ask(on_text):
        on_text("a")
        try:
            await asyncio.sleep(30)
        finally:
            ended.append(True)

    async def go():
        gen = live.pieces(ask, 5, 5)
        assert await anext(gen) == ("text", "a")
        await gen.aclose()

    asyncio.run(go())
    assert ended == [True]


def test_an_error_in_the_call_comes_through():
    async def ask(on_text):
        raise LLMError("limit reached")

    with pytest.raises(LLMError, match="limit reached"):
        asyncio.run(collect(ask))


# ---- the Claude provider, through the real SDK against a pretend server ----------------------------------------

START = {"type": "message_start", "message": {
    "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "content": [], "stop_reason": None,
    "stop_sequence": None, "container": None, "input_transformations": [],
    "usage": {"input_tokens": 12, "output_tokens": 1, "cache_read_input_tokens": 900, "cache_creation_input_tokens": 3}}}


def block(i, start, *deltas):
    return [{"type": "content_block_start", "index": i, "content_block": start},
            *({"type": "content_block_delta", "index": i, "delta": d} for d in deltas),
            {"type": "content_block_stop", "index": i}]


def end(stop="end_turn", **more):
    return [{"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None, **more},
             "usage": {"output_tokens": 40}}, {"type": "message_stop"}]


def words(*parts):
    return [{"type": "text_delta", "text": p} for p in parts]


def claude(*streams):
    """The provider with a real SDK client; each request gets the next stream. Requests are kept in p.sent."""
    queue, sent = list(streams), []

    def handle(request):
        sent.append(json.loads(request.content))
        events = queue.pop(0)
        body = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, text=body)

    p = AnthropicProvider.__new__(AnthropicProvider)
    p.client = anthropic.AsyncAnthropic(api_key="test", max_retries=0, http_client=httpx2.AsyncClient(
        transport=httpx2.MockTransport(handle)))
    p.sent = sent
    return p


def ask_live(p, messages=None, tools_=()):
    got = []
    res = asyncio.run(p.complete("claude-opus-5-6", "system", messages or [{"role": "user", "content": "hello"}],
                                 list(tools_), on_text=got.append))
    return res, got


def test_claude_writes_live_and_returns_the_same_message_as_before():
    p = claude([START, *block(0, {"type": "thinking", "thinking": "", "signature": ""},
                              {"type": "thinking_delta", "thinking": "Jodna hai"},
                              {"type": "signature_delta", "signature": "sig=="}),
                *block(1, {"type": "text", "text": ""}, *words("Kul ", "₹500")), *end()])
    res, got = ask_live(p)
    assert "".join(got) == "Kul ₹500" and "" in got  # thinking is a sign of life, not words
    assert res.text == "Kul ₹500" and res.thinking == "Jodna hai" and res.stop == "end"
    assert (res.usage.input_tokens, res.usage.output_tokens, res.usage.cache_read_tokens) == (12, 40, 900)
    # Claude's own blocks go back to the API in the next question: nothing may be added or lost.
    assert res.raw["content"] == [{"type": "thinking", "thinking": "Jodna hai", "signature": "sig=="},
                                  {"type": "text", "text": "Kul ₹500"}]
    assert p.sent[0]["stream"] is True and p.sent[0]["fallbacks"] == "default"
    assert p.sent[0]["thinking"]["block_binding"] == {"prefix_mismatch_behavior": "drop_block"}


def test_claude_live_tool_call_code_run_and_container():
    ran = {"type": "bash_code_execution_result", "stdout": "7", "stderr": "", "return_code": 0,
           "content": [{"type": "bash_code_execution_output", "file_id": "file_1"}]}
    p = claude([START,
                *block(0, {"type": "server_tool_use", "id": "srvtoolu_1", "name": "bash_code_execution", "input": {}},
                       {"type": "input_json_delta", "partial_json": '{"command": '},
                       {"type": "input_json_delta", "partial_json": '"ls"}'}),
                *block(1, {"type": "bash_code_execution_tool_result", "tool_use_id": "srvtoolu_1", "content": ran}),
                *block(2, {"type": "tool_use", "id": "toolu_1", "name": "sql_query", "input": {}},
                       {"type": "input_json_delta", "partial_json": '{"sql": "SELECT 1"}'}),
                *end("tool_use", container={"id": "cont_1", "expires_at": "2027-01-01T00:00:00Z"})])

    async def meta(fid):
        return "Report.xlsx", "application/x"
    p._meta = meta
    res, got = ask_live(p)
    assert "".join(got) == ""
    assert [(c.name, c.input) for c in res.tool_calls] == [("sql_query", {"sql": "SELECT 1"})] and res.stop == "tool_use"
    assert res.raw["container"] == "cont_1" and res.files[0]["name"] == "Report.xlsx"
    assert res.raw["content"][0]["input"] == {"command": "ls"} and res.raw["content"][1]["content"] == ran


def test_a_paused_turn_carries_on_in_the_same_live_text():
    p = claude([START, *block(0, {"type": "text", "text": ""}, *words("Pehla ")), *end("pause_turn")],
               [START, *block(0, {"type": "text", "text": ""}, *words("doosra")), *end()])
    res, got = ask_live(p)
    assert "".join(got) == res.text == "Pehla doosra"
    assert p.sent[1]["messages"][-1]["role"] == "assistant"


def test_an_error_in_the_middle_of_a_stream_is_a_readable_one():
    p = claude([START, *block(0, {"type": "text", "text": ""}, *words("Kul ")),
                {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}])
    with pytest.raises(LLMError, match="overloaded|busy|again"):
        ask_live(p)


def test_a_stream_that_ends_too_early_is_not_an_answer():
    """Half a table must never pass for the whole one, whether the connection closes quietly or with an error."""
    half = [START, *block(0, {"type": "text", "text": ""}, *words("| Lot 1 | ₹1,250 |", "\n| Lot 2 | ₹2"))]
    with pytest.raises(LLMError, match="connection"):
        ask_live(claude(half))
    with pytest.raises(LLMError, match="connection"):
        ask_live(claude(half[:-1]))

    class Broken(httpx2.AsyncByteStream):
        async def __aiter__(self):
            for e in half[:3]:
                yield f"event: {e['type']}\ndata: {json.dumps(e)}\n\n".encode()
            raise httpx2.ReadError("reset")

    p = claude()
    p.client = anthropic.AsyncAnthropic(api_key="test", max_retries=0, http_client=httpx2.AsyncClient(
        transport=httpx2.MockTransport(lambda r: httpx2.Response(
            200, headers={"content-type": "text/event-stream"}, stream=Broken()))))
    with pytest.raises(LLMError, match="connection"):
        ask_live(p)


def test_without_on_text_nothing_is_streamed():
    p = claude()
    seen = {}

    async def create(**kw):
        seen.update(kw)

        class R:
            def to_dict(self):
                return {"content": [{"type": "text", "text": "hi"}], "stop_reason": "end_turn", "usage": {}}
        return R()

    from types import SimpleNamespace
    p.client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    res = asyncio.run(p.complete("claude-opus-5-6", "system", [{"role": "user", "content": "hello"}], []))
    assert res.text == "hi" and "stream" not in seen


def test_what_a_declined_model_had_started_is_left_out():
    fallback = {"type": "fallback", "from": {"model": "a"}, "to": {"model": "b"}}
    kept = without_declined([
        {"type": "thinking", "thinking": "x", "signature": "s"}, {"type": "text", "text": "Kul "},
        {"type": "server_tool_use", "id": "s1", "name": "web_search", "input": {}},
        {"type": "web_search_tool_result", "tool_use_id": "s1", "content": []},
        {"type": "server_tool_use", "id": "s2", "name": "web_search", "input": {}},
        {"type": "tool_use", "id": "t1", "name": "wa_send", "input": {}},
        fallback, {"type": "thinking", "thinking": "y", "signature": "s"}, {"type": "text", "text": "₹500"},
        {"type": "tool_use", "id": "t2", "name": "sql_query", "input": {}}])
    assert [(b["type"], b.get("id")) for b in kept] == [
        ("text", None), ("server_tool_use", "s1"), ("web_search_tool_result", None), ("fallback", None),
        ("thinking", None), ("text", None), ("tool_use", "t2")]
    same = [{"type": "thinking", "thinking": "x", "signature": "s"}, {"type": "tool_use", "id": "t1"}]
    assert without_declined(same) == same


# ---- the agent loop -------------------------------------------------------------------------------------------

class Live:
    """A provider that writes live. script: pieces (str), an exception to raise, a delay (float), or the result."""
    streams = True

    def __init__(self, *scripts):
        self.scripts, self.messages = list(scripts), []

    async def complete(self, model, system, messages, tools_, effort="medium", on_text=None):
        self.messages.append(list(messages))
        for x in self.scripts.pop(0):
            if isinstance(x, str):
                on_text(x)
            elif isinstance(x, float):
                await asyncio.sleep(x)
            elif isinstance(x, Exception):
                raise x
            else:
                return x


@pytest.fixture
def agent(monkeypatch):
    providers = {}

    async def classify(text, conv_id, chosen=False):
        return {"intent": "chat", "complex": False, "by": "rules"}

    monkeypatch.setattr(router, "classify", classify)
    monkeypatch.setattr(router, "pick_model", lambda choice, route: (A, "test"))
    monkeypatch.setattr(router, "next_model", lambda route, tried: None if B["id"] in tried else B)
    monkeypatch.setattr(orchestrator, "get_provider", lambda name: providers[name])
    monkeypatch.setattr(orchestrator, "system_prompt", lambda *a, **k: "system")
    monkeypatch.setattr(orchestrator, "_restore_history", lambda conv_id: [])
    monkeypatch.setattr(store, "month_spend_inr", lambda: 0)
    monkeypatch.setattr(store, "get_bot", lambda bot_id: {"id": "default", "name": "BSM Agent", "plugins": None})
    monkeypatch.setattr(store, "record_usage", lambda *a, **k: None)
    monkeypatch.setattr(tools, "enabled_tools", lambda plugins, email: [])
    yield providers
    orchestrator.HISTORY.pop("live-test", None)


def run(until=None):
    """All events; with `until`, the page goes away (Stop) right after the first event of that type."""
    async def go():
        out = []
        gen = orchestrator.run("live-test", "hello")
        async for ev in gen:
            out.append(ev)
            if ev["type"] == until:
                await gen.aclose()
                break
        return out
    return asyncio.run(go())


def test_the_answer_is_sent_in_pieces_and_then_whole(agent):
    agent["pa"] = Live(["Kul ", 0.2, "₹500", reply("Kul ₹500")])
    events = run()
    assert [e["text"] for e in events if e["type"] == "answer_delta"] == ["Kul ", "₹500"]
    assert [e["type"] for e in events][-2:] == ["answer", "done"] and events[-2]["text"] == "Kul ₹500"
    assert orchestrator.HISTORY["live-test"][-1]["text"] == "Kul ₹500"


def test_a_model_that_fails_midway_hands_over(agent):
    agent["pa"] = Live(["Adha jaw", 0.1, LLMError("Claude is busy")])
    agent["pb"] = Live(["B ka ", "jawab", reply("B ka jawab", model="model-b")])
    events = run()
    kinds = [e["type"] for e in events]
    # A route event stands between the two: the page clears the unfinished words there.
    assert kinds.index("answer_delta") < kinds.index("route", 1) < len(kinds) - 1 - kinds[::-1].index("answer_delta")
    assert events[-2]["text"] == "B ka jawab"


def test_a_long_answer_still_being_written_is_not_cut_off(agent, monkeypatch):
    monkeypatch.setattr(orchestrator, "MODEL_TIMEOUT", 0.2)
    agent["pa"] = Live(["a", 0.12, "b", 0.12, "c", 0.12, reply("abc")])
    assert run()[-2]["text"] == "abc"


def test_stop_keeps_what_was_written_for_the_next_question(agent):
    agent["pa"] = Live(["Kul ₹500 aur", 5.0, reply("never")], [reply("theek")])
    run(until="answer_delta")
    last = orchestrator.HISTORY["live-test"][-1]
    assert last["role"] == "assistant" and last["text"].startswith("Kul ₹500 aur") and last["tool_calls"] == []
    run()
    assert [m["role"] for m in agent["pa"].messages[-1]] == ["user", "assistant", "user"]


def test_providers_that_cannot_stream_are_asked_the_old_way(agent):
    class Old:
        async def complete(self, model, system, messages, tools_, effort="medium"):
            return LLMResult(text="purana", tool_calls=[], usage=Usage(), stop="end", served_model="m")
    agent["pa"] = Old()
    events = run()
    assert not [e for e in events if e["type"] == "answer_delta"] and events[-2]["text"] == "purana"


@pytest.mark.db
def test_a_stopped_answer_is_saved_as_far_as_it_was_written(client, monkeypatch):
    from app import main

    async def fake_run(*a, **k):
        yield {"type": "route", "model": "m"}
        yield {"type": "answer_delta", "text": "Kul "}
        yield {"type": "answer_delta", "text": "₹500"}
        yield {"type": "llm", "text": ""}  # the last step is over; the whole answer was about to be sent
        raise asyncio.CancelledError  # the person pressed Stop: the request is cancelled

    monkeypatch.setattr(main.orchestrator, "run", fake_run)
    conv, _ = store.ensure_conversation(None, "kitna hai", None, "")

    async def go():
        body = main.ChatIn(message="kitna hai", conversation_id=conv)
        from types import SimpleNamespace
        monkeypatch.setattr(main, "_person", lambda r: main.access.FULL)
        monkeypatch.setattr(main.store, "ensure_conversation", lambda *a: (conv, "agent"))
        res = await main.chat(body, SimpleNamespace())
        seen = []
        with pytest.raises(asyncio.CancelledError):
            async for x in res.body_iterator:
                seen.append(x)
        return seen
    seen = asyncio.run(go())
    assert any("answer_delta" in s for s in seen)
    saved = store.messages(conv)[-1]
    meta = json.loads(saved["meta"])
    assert saved["role"] == "assistant" and saved["content"] == "Kul ₹500" and meta["stopped"] is True
    assert [s["type"] for s in meta["steps"]] == ["route", "llm"]  # the pieces themselves are not saved




def test_stop_while_a_tool_runs_leaves_a_chat_every_model_accepts(agent, monkeypatch):
    """The tool call has no result then; no model takes such a call back, so the next question starts without it."""
    from app.llm.base import ToolCall
    call = ToolCall(id="t1", name="nothing", input={})
    agent["pa"] = Live([LLMResult(text="", tool_calls=[call], usage=Usage(), stop="tool_use", served_model="m")],
                       [reply("theek")])
    run(until="tool_call")
    run()
    assert [m["role"] for m in agent["pa"].messages[-1]][-1] == "user"
    assert not any(m.get("tool_calls") for m in agent["pa"].messages[-1])


# ---- an answer that ends early is paid for too --------------------------------------------------------------------

@pytest.fixture
def lost():
    from app.llm import live
    got = []
    token = live.LOST.set(lambda model, u: got.append((model, u.input_tokens, u.cache_read_tokens, u.cache_write_tokens, u.output_tokens)))
    yield got
    live.LOST.reset(token)


def test_a_broken_off_answer_tells_what_it_cost(lost):
    with pytest.raises(LLMError):
        ask_live(claude([START, *block(0, {"type": "text", "text": ""}, *words("x" * 400))[:2]]))
    assert lost == [("claude-opus-5-6", 12, 900, 3, 100)]  # words so far: about 4 characters a token


def test_a_stopped_answer_tells_what_it_cost(lost):
    p = claude([START, *block(0, {"type": "text", "text": ""}, *words("x" * 40)), *end()])

    def stop(_):
        raise asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(p.complete("claude-opus-5-6", "system", [{"role": "user", "content": "hello"}], [], on_text=stop))
    assert len(lost) == 1 and lost[0][:4] == ("claude-opus-5-6", 12, 900, 3)


def test_a_finished_answer_is_not_counted_twice(lost):
    ask_live(claude([START, *block(0, {"type": "text", "text": ""}, *words("ok")), *end()]))
    assert lost == []


def test_the_agent_writes_a_lost_answer_down(agent, monkeypatch):
    from app import catalog
    from app.llm import live
    noted = []
    monkeypatch.setattr(store, "record_usage", lambda conv, model, provider, purpose, u, cost: noted.append((conv, model, purpose, cost)))

    class Breaks(Live):
        async def complete(self, *a, **k):
            live.LOST.get()("claude-opus-5-6", Usage(input_tokens=1000, output_tokens=100))
            raise LLMError("broke off")
    agent["pa"], agent["pb"] = Breaks(), Live(["B", reply("B", model="model-b")])
    run()
    assert noted[0] == ("live-test", "claude-opus-5-6", "agent", catalog.cost_inr(catalog.find("claude-opus-5-6"), 1000, 100))
