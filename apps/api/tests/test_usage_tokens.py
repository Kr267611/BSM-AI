"""The Usage page counts all input tokens, including the ones Claude read from or wrote to its prompt cache."""

import pytest

from app import store
from app.llm.base import Usage

pytestmark = pytest.mark.db


def test_usage_counts_cached_input(client):
    store.record_usage(None, "test-usage-model", "anthropic", "agent",
                       Usage(input_tokens=72, output_tokens=10, cache_read_tokens=5000, cache_write_tokens=3000), 1.0)
    try:
        H = {"authorization": "Bearer " + client.post("/api/login", json={"password": "test-password"}).json()["token"]}
        row = next(r for r in client.get("/api/usage", headers=H).json()["by_model"] if r["model"] == "test-usage-model")
        assert row["input_tokens"] == 8072
        assert row["cache_read_tokens"] == 5000 and row["cache_write_tokens"] == 3000
    finally:
        store.execute("DELETE FROM usage WHERE model='test-usage-model'")


# ---- where this month's money goes -------------------------------------------------------------------------------

@pytest.fixture
def month():
    """Usage of this month only as the test writes it: what was there is put back."""
    kept = store.rows("SELECT * FROM usage")
    store.execute("DELETE FROM usage")
    yield
    store.execute("DELETE FROM usage")
    store.execute("DELETE FROM conversations WHERE id LIKE 'usage-chat-%'")
    store.execute("DELETE FROM messages WHERE conversation_id LIKE 'usage-chat-%'")
    for r in kept:
        store.execute(f"INSERT INTO usage ({', '.join(r)}) VALUES ({', '.join(['%s'] * len(r))})", tuple(r.values()))


def spent(conv, u, purpose="agent", model="claude-opus-5-6"):
    from app import catalog
    m = catalog.find(model)
    cost = catalog.cost_inr(m, u.input_tokens, u.output_tokens, u.cache_read_tokens, u.cache_write_tokens, u.web_searches,
                            u.cache_write_1h_tokens)
    store.record_usage(conv, model, "anthropic", purpose, u, cost)
    return cost


def usage(client):
    H = {"authorization": "Bearer " + client.post("/api/login", json={"password": "test-password"}).json()["token"]}
    return client.get("/api/usage", headers=H).json()["month"]


def test_the_month_is_split_by_what_was_paid_for(client, month):
    total = spent(None, Usage(input_tokens=1_000, output_tokens=10_000, cache_read_tokens=800_000, cache_write_tokens=100_000,
                              cache_write_1h_tokens=40_000, web_searches=5))
    m = usage(client)
    parts = {p["key"]: p["cost_inr"] for p in m["parts"]}
    inr = lambda usd: round(usd * 88, 2)  # noqa: E731
    assert parts == {"answers": inr(0.20), "writing": inr(0.30 + 0.32), "reading": inr(0.16), "plain": inr(0.004),
                     "other": inr(0.05)}
    assert round(sum(parts.values()), 1) == round(total, 1)
    assert m["from_cache_pct"] == 89  # 800 of 901 thousand tokens read


def test_no_share_from_the_cache_without_claude_calls(client, month):
    store.record_usage(None, "some-embedding", "voyage", "embedding", Usage(input_tokens=500), 0.4)
    m = usage(client)
    assert m["from_cache_pct"] is None and [(p["key"], p["cost_inr"]) for p in m["parts"]] == [("other", 0.4)]


def test_cost_by_person_is_for_admins(client, month):
    from app import access, main
    from types import SimpleNamespace
    for n, email in enumerate(["asha@example.com", "asha@example.com", "ravi@example.com"]):
        store.execute("INSERT INTO conversations (id, title, created_at, updated_at, user_email) VALUES (%s,'Secret title',0,0,%s)",
                      (f"usage-chat-{n}", email))
        store.add_message(f"usage-chat-{n}", "user", "q")
        spent(f"usage-chat-{n}", Usage(output_tokens=10_000 * 2 ** n))
    spent(None, Usage(output_tokens=1_000))
    people = usage(client)["people"]
    assert [(p["person"], p["cost_inr"]) for p in people] == [
        ("ravi@example.com", 70.4), ("asha@example.com", 52.8), ("", 1.76)]
    assert [p["questions"] for p in people[:2]] == [1, 2]
    assert "Secret" not in str(people)
    request = SimpleNamespace(state=SimpleNamespace(person=access.Person("x@example.com", modules={"usage": "view"})))
    assert main.usage(request)["month"]["people"] is None
