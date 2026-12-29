"""Money never stops an answer: spend is counted and shown on the Usage page, but no question is refused or cut short for it.
Only an endless loop is stopped, and then the person can say "continue"."""

import asyncio

import pytest

from app import config, orchestrator, router, store, tools
from app.llm.base import LLMResult, ToolCall, ToolSpec, Usage

OPUS = {"id": "claude-opus-5-6", "label": "Claude Opus 5.6", "provider": "pa", "input_usd": 4.0, "output_usd": 20.0,
        "cache_read_usd": 0.2}
DEAR = Usage(input_tokens=1_000_000)  # about ₹352 a call
CHAT = "money-test"


class Works:
    """Looks something up `steps` times, then answers."""

    def __init__(self, steps):
        self.steps, self.seen = steps, []

    async def complete(self, model, system, messages, tools_, effort="medium"):
        self.seen.append(list(messages))
        if len(self.seen) <= self.steps:
            call = ToolCall(f"t{len(self.seen)}", "look", {})
            return LLMResult(text="", tool_calls=[call], usage=DEAR, stop="tool_use", served_model=OPUS["id"])
        return LLMResult(text="Kul ₹500", tool_calls=[], usage=DEAR, stop="end", served_model=OPUS["id"])


@pytest.fixture
def ask(monkeypatch):
    async def classify(text, conv_id, chosen=False):
        return {"intent": "data", "complex": False, "by": "rules"}

    look = tools.Tool(ToolSpec("look", "looks", {"type": "object", "properties": {}}), lambda args: {"rows": []}, plugin=None)
    monkeypatch.setattr(router, "classify", classify)
    monkeypatch.setattr(router, "pick_model", lambda choice, route: (OPUS, "test"))
    monkeypatch.setattr(orchestrator, "system_prompt", lambda *a, **k: "system")
    monkeypatch.setattr(orchestrator, "_restore_history", lambda conv_id: [])
    monkeypatch.setattr(store, "month_spend_inr", lambda: 10_000_000)
    monkeypatch.setattr(store, "get_bot", lambda bot_id: {"id": "default", "name": "BSM Agent", "plugins": None})
    monkeypatch.setattr(store, "record_usage", lambda *a, **k: None)
    monkeypatch.setattr(tools, "enabled_tools", lambda plugins, email: [look])
    monkeypatch.setattr(tools, "refusal", lambda *a, **k: None)

    def go(provider, text="total batao"):
        monkeypatch.setattr(orchestrator, "get_provider", lambda name: provider)

        async def run():
            return [ev async for ev in orchestrator.run(CHAT, text)]
        events = asyncio.run(run())
        return next((e["text"] for e in events if e["type"] == "answer"), None), events
    yield go
    orchestrator.forget(CHAT)


def test_a_month_over_the_budget_still_gets_answers(ask):
    answer, events = ask(Works(0))
    assert answer == "Kul ₹500" and not [e for e in events if e["type"] == "error"]


def test_a_dear_question_is_finished(ask):
    works = Works(20)  # about ₹7,000, and more steps than the old limit of 15
    assert ask(works)[0] == "Kul ₹500" and len(works.seen) == 21


def test_an_endless_loop_is_stopped_and_can_go_on(ask, monkeypatch):
    monkeypatch.setattr(orchestrator, "MAX_STEPS", 3)
    works = Works(4)
    answer, _ = ask(works)
    assert "continue" in answer and "₹" not in answer and len(works.seen) == 3
    assert ask(works, "continue")[0] == "Kul ₹500"  # with everything it had found
    assert sum(m["role"] == "tool" for m in works.seen[-1]) == 4


def test_there_is_room_for_long_work():
    assert config.MAX_STEPS >= 40 and config.SCREEN_MAX_STEPS >= 100
    assert config.MAX_SECONDS >= 1800 and config.SCREEN_MAX_SECONDS >= 1800
