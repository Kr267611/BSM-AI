"""Messages saved within one clock tick still come back in the order they were saved.

Windows' clock moves in 15.6 ms steps, so a question and its answer can share created_at; the message id is
random, so it cannot break the tie. (Needs Postgres.)"""

import pytest

from app import orchestrator, store

pytestmark = pytest.mark.db


@pytest.fixture
def frozen_clock(monkeypatch):
    monkeypatch.setattr(store.time, "time", lambda: 1_700_000_000.0)


def test_saved_order_is_kept_when_the_clock_does_not_move(client, frozen_clock):
    conv, _ = store.ensure_conversation(None, "q0", None, "a@example.com")
    texts = [f"m{i}" for i in range(12)]
    for i, t in enumerate(texts):
        store.add_message(conv, "user" if i % 2 == 0 else "assistant", t)
    assert [m["content"] for m in store.messages(conv)] == texts


def test_history_rebuilt_in_order_when_the_clock_does_not_move(client, frozen_clock):
    conv, _ = store.ensure_conversation(None, "q0", None, "a@example.com")
    for i in range(6):
        store.add_message(conv, "user", f"q{i}")
        store.add_message(conv, "assistant", f"a{i}")
    store.add_message(conv, "user", "now")
    orchestrator.HISTORY.pop(conv, None)
    h = orchestrator._restore_history(conv)
    assert [m.get("content") or m.get("text") for m in h] == [x for i in range(6) for x in (f"q{i}", f"a{i}")]
