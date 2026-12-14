"""The AI router (a model call that sorts the question before the answer starts) must never make a simple question slow.

Live, "hyy" took 26 s: the answer could not start until the router model replied, and that call had no time limit.
"""

import asyncio
import time

import pytest

from app import router, store
from app.llm.base import LLMResult, Usage

R = {"id": "router-model", "label": "Router Model", "provider": "pr", "input_usd": 0.0, "output_usd": 0.0,
     "cache_read_usd": 0.0}


class FakeRouter:
    def __init__(self):
        self.calls = 0
        self.delay = 0.0

    async def complete(self, model, system, messages, tools_, effort="medium"):
        self.calls += 1
        await asyncio.sleep(self.delay)
        return LLMResult(text='{"intent": "data", "complex": true}', tool_calls=[], usage=Usage(), stop="end",
                         served_model=model)


@pytest.fixture
def fake(monkeypatch):
    f = FakeRouter()
    monkeypatch.setattr(router, "ROUTER_MODE", "auto")
    monkeypatch.setattr(router, "_cheapest_real_model", lambda: R)
    monkeypatch.setattr(router, "get_provider", lambda name: f)
    monkeypatch.setattr(store, "record_usage", lambda *a, **k: None)
    return f


def classify(text, **kw):
    return asyncio.run(router.classify(text, None, **kw))


def test_chosen_model_skips_ai_router(fake):
    route = classify("90 din se zyada outstanding parties ka salesman wise comparison", chosen=True)
    assert fake.calls == 0
    assert route["by"] == "rules"


def test_short_greeting_skips_ai_router(fake):
    for text in ["hyy", "or bhai", "kya haal hai"]:
        route = classify(text)
        assert route == {"intent": "chat", "complex": False, "by": "rules"}, text
    assert fake.calls == 0


def test_slow_ai_router_gives_up_quickly(fake, monkeypatch):
    monkeypatch.setattr(router, "ROUTER_TIMEOUT", 0.2)
    fake.delay = 30
    started = time.monotonic()
    route = classify("90 din se zyada outstanding parties ka salesman wise comparison")
    assert time.monotonic() - started < 2
    assert route["by"] == "rules"


def test_ai_router_still_sorts_real_questions(fake):
    route = classify("90 din se zyada outstanding parties ka salesman wise comparison")
    assert fake.calls == 1
    assert route["by"] == "Router Model" and route["intent"] == "data" and route["complex"] is True
    assert route["seconds"] >= 0
