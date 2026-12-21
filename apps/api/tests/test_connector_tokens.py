"""Tokens of custom connectors are kept locked in the database, like Google tokens."""

import time
import uuid

import pytest

from app import auth, mcp_hub, store

TOKEN = "sk-sample-connector-token"


@pytest.fixture
def secret_set(monkeypatch):
    monkeypatch.setattr(auth, "SECRET_SET", True)


def test_locked_token_does_not_show_and_opens_again(secret_set):
    locked = mcp_hub.lock_token(TOKEN)
    assert TOKEN not in locked and locked.startswith("enc:")
    assert mcp_hub.unlock_token(locked) == TOKEN


def test_no_token_stays_empty(secret_set):
    assert mcp_hub.lock_token("") == "" and mcp_hub.unlock_token("") == ""


def test_old_unlocked_token_still_works(secret_set):
    assert mcp_hub.unlock_token(TOKEN) == TOKEN


def test_token_locked_under_another_secret_is_dropped(secret_set, monkeypatch):
    locked = mcp_hub.lock_token(TOKEN)
    monkeypatch.setattr(auth, "APP_SECRET", b"another-secret")
    assert mcp_hub.unlock_token(locked) == ""


def test_without_app_secret_the_token_is_kept_as_before(monkeypatch):
    # The secret then changes on every restart, so a locked token could never be opened again.
    monkeypatch.setattr(auth, "SECRET_SET", False)
    assert mcp_hub.lock_token(TOKEN) == TOKEN


@pytest.mark.db
def test_old_tokens_in_the_database_get_locked(client, secret_set):
    sid = "t" + uuid.uuid4().hex[:8]
    store.execute("INSERT INTO mcp_servers VALUES (%s,%s,%s,%s,%s)",
                  (sid, "Sample", "https://mcp.example.com/mcp", TOKEN, time.time()))
    try:
        mcp_hub.lock_old_tokens()
        saved = store.rows("SELECT token FROM mcp_servers WHERE id=%s", (sid,))[0]["token"]
        assert TOKEN not in saved and mcp_hub.unlock_token(saved) == TOKEN
        mcp_hub.lock_old_tokens()  # a second run leaves it alone
        assert store.rows("SELECT token FROM mcp_servers WHERE id=%s", (sid,))[0]["token"] == saved
    finally:
        store.execute("DELETE FROM mcp_servers WHERE id=%s", (sid,))
