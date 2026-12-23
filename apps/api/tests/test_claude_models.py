"""Claude Opus 5.6 and Sonnet 5.6: in the catalog, first in line, and safe when a chat's instructions change.
No real API calls: the provider gets a fake client."""

import logging

import pytest

from app import catalog
from tests.test_claude_tools import ask, provider, reply

BINDING = "thinking-binding-controls-2026-08-01"
FALLBACK = "server-side-fallback-2026-07-01"
CLAUDE = ["claude-opus-5-6", "claude-sonnet-5-6", "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]


@pytest.mark.parametrize("model_id,label,price", [
    ("claude-opus-5-6", "Claude Opus 5.6", (4.0, 20.0, 0.20)),
    ("claude-sonnet-5-6", "Claude Sonnet 5.6", (2.0, 10.0, 0.10)),
])
def test_new_models_are_in_the_catalog(model_id, label, price):
    m = catalog.find(model_id)
    assert m and m["label"] == label and m["provider"] == "anthropic"
    assert (m["input_usd"], m["output_usd"], m["cache_read_usd"]) == price


def test_new_models_come_before_the_old_ones():
    for tier in ("main", "power"):
        order = catalog.tier_candidates(tier)
        assert order[0] == "claude-opus-5-6"
        assert order.index("claude-sonnet-5-6") < order.index("claude-sonnet-5-5")
        assert "claude-opus-5-5" in order  # still there to take over
    fast = catalog.tier_candidates("fast")
    assert fast[0] == "claude-haiku-5-5" and "claude-sonnet-5-6" in fast


@pytest.mark.parametrize("model", CLAUDE)
def test_a_changed_prompt_drops_old_thinking_instead_of_an_error(model):
    p = provider(reply([{"type": "text", "text": "ok"}], model=model))
    ask(p, model=model)
    call = p.client.calls[0]
    assert call["thinking"] == {"type": "adaptive", "display": "summarized",
                                "block_binding": {"prefix_mismatch_behavior": "drop_block"}}
    assert BINDING in call["betas"]


@pytest.mark.parametrize("model", CLAUDE)
def test_refused_questions_fall_back_on_opus_and_sonnet_only(model):
    p = provider(reply([{"type": "text", "text": "ok"}], model=model))
    ask(p, model=model)
    call = p.client.calls[0]
    has_fallback = "haiku" not in model
    assert (FALLBACK in call["betas"]) == has_fallback
    assert (call.get("fallbacks") == "default") == has_fallback


def test_dropped_thinking_is_logged(caplog):
    r = reply([{"type": "text", "text": "ok"}], model="claude-opus-5-6")
    r.data["input_transformations"] = [
        {"type": "thinking_dropped", "path": "messages.1.content.0", "reason": "prefix_binding_mismatch"},
        {"type": "thinking_dropped", "path": "messages.3.content.0", "reason": "model_binding_mismatch"}]
    with caplog.at_level(logging.WARNING):
        ask(provider(r), model="claude-opus-5-6")
    assert [m for m in caplog.messages if "1 thinking block(s)" in m and "claude-opus-5-6" in m]
