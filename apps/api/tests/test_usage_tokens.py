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
