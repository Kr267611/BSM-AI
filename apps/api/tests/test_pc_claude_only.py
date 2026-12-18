"""Office PC tools reach Claude only: free models may train on what they are sent."""

import asyncio

import pytest

from app import orchestrator, router, store, tools
from app.llm.base import LLMResult, ToolCall, ToolSpec, Usage

CLAUDE = {"id": "claude-x", "label": "Claude X", "provider": "anthropic", "input_usd": 0.0, "output_usd": 0.0, "cache_read_usd": 0.0}
GROQ = {"id": "groq-x", "label": "Groq X", "provider": "groq", "input_usd": 0.0, "output_usd": 0.0, "cache_read_usd": 0.0}
PC = "pc_ab12cd34__list_files"


def reply(text="", calls=(), model="m"):
    return LLMResult(text=text, tool_calls=list(calls), usage=Usage(), stop="tool_use" if calls else "end", served_model=model)


class Fake:
    def __init__(self, replies):
        self.replies, self.seen = list(replies), []

    async def complete(self, model, system, messages, specs, effort="medium"):
        self.seen.append({"specs": [s.name for s in specs], "system": system})
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def pc_tool(calls):
    async def run(args):
        calls.append(args)
        return {"entries": [{"name": "a.xlsx"}]}
    return tools.Tool(ToolSpec(PC, "[Office PC] list", {"type": "object", "properties": {}}), run=None, arun=run,
                      plugin=None, claude_only=True)


def sql_tool():
    return tools.Tool(ToolSpec("sql_query", "sql", {"type": "object", "properties": {}}), run=lambda a: {}, plugin=None)


@pytest.fixture
def agent(monkeypatch):
    state = {"first": GROQ, "providers": {}, "calls": []}

    async def classify(text, conv_id, chosen=False):
        return {"intent": "data", "complex": False, "by": "rules"}

    monkeypatch.setattr(router, "classify", classify)
    monkeypatch.setattr(router, "pick_model", lambda choice, route: (state["first"], "test"))
    monkeypatch.setattr(router, "next_model", lambda route, tried: GROQ if GROQ["id"] not in tried else None)
    monkeypatch.setattr(orchestrator, "get_provider", lambda name: state["providers"][name])
    monkeypatch.setattr(store, "month_spend_inr", lambda: 0)
    monkeypatch.setattr(store, "get_bot", lambda bot_id: {"id": "default", "name": "BSM Agent", "plugins": None})
    monkeypatch.setattr(store, "record_usage", lambda *a, **k: None)
    monkeypatch.setattr(store, "memory_texts", lambda: [])
    monkeypatch.setattr(store, "verified_queries", lambda: [])
    monkeypatch.setattr(tools, "enabled_tools", lambda plugins, email: [sql_tool(), pc_tool(state["calls"])])
    yield state
    orchestrator.HISTORY.pop("pc-test", None)


def run():
    async def go():
        return [ev async for ev in orchestrator.run("pc-test", "Accounts folder me kya hai?")]
    return asyncio.run(go())


def test_visible_specs_hides_pc_tools_for_groq():
    ts = [sql_tool(), pc_tool([])]
    assert [s.name for s in orchestrator.visible_specs(ts, "groq")] == ["sql_query"]
    assert [s.name for s in orchestrator.visible_specs(ts, "anthropic")] == ["sql_query", PC]


def test_pc_tools_refused_on_non_claude(agent):
    groq = Fake([reply(calls=[ToolCall("t1", PC, {"folder": "Accounts"})]), reply("Claude chuno")])
    agent["providers"] = {"groq": groq}
    ev = run()
    assert PC not in groq.seen[0]["specs"] and "sql_query" in groq.seen[0]["specs"]
    assert "Claude" in groq.seen[0]["system"]
    res = next(e for e in ev if e["type"] == "tool_result")
    assert res["ok"] is False and "only on Claude models" in res["error"]
    assert agent["calls"] == []


def test_pc_tools_work_on_claude(agent):
    claude = Fake([reply(calls=[ToolCall("t1", PC, {"folder": "Accounts"})]), reply("a.xlsx hai")])
    agent["first"], agent["providers"] = CLAUDE, {"anthropic": claude}
    ev = run()
    assert PC in claude.seen[0]["specs"]
    assert agent["calls"] == [{"folder": "Accounts"}]
    assert next(e for e in ev if e["type"] == "answer")["text"] == "a.xlsx hai"


def test_fallback_from_claude_drops_pc_tools(agent):
    from app.llm.base import LLMError
    claude = Fake([LLMError("overloaded")])
    groq = Fake([reply("ok")])
    agent["first"], agent["providers"] = CLAUDE, {"anthropic": claude, "groq": groq}
    run()
    assert PC in claude.seen[0]["specs"] and PC not in groq.seen[0]["specs"]


def test_big_pc_file_is_capped_not_failed():
    """A PC file result has rows but no row_count: the model still gets a capped copy instead of a tool error."""
    import json
    big = {"kind": "excel", "columns": ["party"], "rows": [[f"P{i}"] for i in range(200)], "truncated": True}
    out = json.loads(tools.for_model(big))
    assert len(out["rows"]) == tools.ROWS_TO_MODEL and "200" in out["note"]
