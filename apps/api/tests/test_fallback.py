"""A question never stops because one model fails: hang, error, empty reply or refusal → the next model answers."""

import asyncio

import pytest

from app import orchestrator, router, store, tools
from app.llm.base import LLMError, LLMResult, Usage

A = {"id": "model-a", "label": "Model A", "provider": "pa", "input_usd": 0.0, "output_usd": 0.0, "cache_read_usd": 0.0}
B = {"id": "model-b", "label": "Model B", "provider": "pb", "input_usd": 0.0, "output_usd": 0.0, "cache_read_usd": 0.0}


def reply(text="", stop="end", model="model-x"):
    return LLMResult(text=text, tool_calls=[], usage=Usage(), stop=stop, served_model=model)


class Fake:
    def __init__(self, behave):
        self.behave, self.calls = behave, 0

    async def complete(self, model, system, messages, tools_, effort="medium"):
        self.calls += 1
        return await self.behave()


@pytest.fixture
def agent(monkeypatch):
    """Model A answers first; Model B is the only backup. Returns a setter for A's and B's behaviour."""
    providers = {"pa": Fake(None), "pb": Fake(lambda: _ret(reply("B ka jawab", model="model-b")))}

    async def classify(text, conv_id, chosen=False):
        return {"intent": "chat", "complex": False, "by": "rules"}

    monkeypatch.setattr(router, "classify", classify)
    monkeypatch.setattr(router, "pick_model", lambda choice, route: (A, "test"))
    monkeypatch.setattr(router, "next_model", lambda route, tried: None if B["id"] in tried else B)
    monkeypatch.setattr(orchestrator, "get_provider", lambda name: providers[name])
    monkeypatch.setattr(orchestrator, "system_prompt", lambda *a, **k: "system")
    monkeypatch.setattr(store, "month_spend_inr", lambda: 0)
    monkeypatch.setattr(store, "get_bot", lambda bot_id: {"id": "default", "name": "BSM Agent", "plugins": None})
    monkeypatch.setattr(store, "record_usage", lambda *a, **k: None)
    monkeypatch.setattr(tools, "enabled_tools", lambda plugins, email: [])
    yield providers
    orchestrator.HISTORY.pop("fallback-test", None)


async def _ret(v):
    return v


def run():
    async def go():
        return [ev async for ev in orchestrator.run("fallback-test", "hello")]
    return asyncio.run(go())


def answer(events):
    return next((e["text"] for e in events if e["type"] == "answer"), None)


def handovers(events):
    return [e["reason"] for e in events if e["type"] == "route" and e.get("model") == B["id"]]


def test_hanging_model_hands_over(agent, monkeypatch):
    monkeypatch.setattr(orchestrator, "MODEL_TIMEOUT", 0.2)

    async def hang():
        await asyncio.sleep(30)
    agent["pa"].behave = hang
    ev = run()
    assert answer(ev) == "B ka jawab"
    assert "Model A" in handovers(ev)[0] and "second" in handovers(ev)[0]


def test_unexpected_error_hands_over(agent):
    async def boom():
        raise RuntimeError("socket closed")
    agent["pa"].behave = boom
    ev = run()
    assert answer(ev) == "B ka jawab"
    assert "socket closed" in handovers(ev)[0]


def test_model_error_hands_over(agent):
    async def limit():
        raise LLMError("Groq limit reached for now.")
    agent["pa"].behave = limit
    assert answer(run()) == "B ka jawab"


def test_empty_reply_hands_over(agent):
    agent["pa"].behave = lambda: _ret(reply(""))
    ev = run()
    assert answer(ev) == "B ka jawab"
    assert "empty" in handovers(ev)[0]
    # the empty turn is not kept in the chat history
    assert [m.get("text") for m in orchestrator.HISTORY["fallback-test"] if m["role"] == "assistant"] == ["B ka jawab"]


def test_refusal_hands_over(agent):
    agent["pa"].behave = lambda: _ret(reply("", stop="refusal"))
    ev = run()
    assert answer(ev) == "B ka jawab"
    assert "declined" in handovers(ev)[0]


def test_all_models_fail_says_which_were_tried(agent):
    async def limit():
        raise LLMError("limit reached")
    agent["pa"].behave = limit
    agent["pb"].behave = limit
    ev = run()
    err = next(e["message"] for e in ev if e["type"] == "error")
    assert "Model A" in err and "Model B" in err
    assert answer(ev) is None
    assert orchestrator.HISTORY["fallback-test"] == []  # unanswered question dropped


def test_empty_reply_kept_when_no_other_model(agent):
    agent["pa"].behave = lambda: _ret(reply(""))
    agent["pb"].behave = lambda: _ret(reply(""))
    assert answer(run()) == "(empty answer)"


def test_claude_gets_longer_wait_than_free_models(agent, monkeypatch):
    """Claude with thinking or code execution can take minutes in one call: it is not cut at the free-model timeout."""
    claude = {**A, "provider": "anthropic"}
    monkeypatch.setattr(router, "pick_model", lambda choice, route: (claude, "test"))
    monkeypatch.setattr(orchestrator, "MODEL_TIMEOUT", 0.2)
    monkeypatch.setattr(orchestrator, "CLAUDE_TIMEOUT", 3)

    async def slow():
        await asyncio.sleep(0.6)
        return reply("Claude ka jawab", model="model-a")
    agent["anthropic"] = Fake(slow)
    ev = run()
    assert answer(ev) == "Claude ka jawab" and handovers(ev) == []


def test_question_time_limit_is_ten_minutes():
    from app import config
    assert config.MAX_SECONDS >= 600
