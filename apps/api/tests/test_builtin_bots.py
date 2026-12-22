"""Built-in bots get the current (English) description and starter questions, unless an admin edited them."""

import json

import pytest

from app import store

pytestmark = pytest.mark.db


def test_builtin_bot_text_updated_unless_edited(client):
    store.execute("UPDATE bots SET description=%s, starters=%s WHERE id='fms'",
                  (store.OLD_BOT_TEXT["fms"][0], json.dumps(["FMS mein kaunse tasks pending hain?"])))
    store.execute("UPDATE bots SET description=%s WHERE id=%s", ("Our own words", store.DEFAULT_BOT))
    try:
        store.init()
        rows = {r["id"]: r for r in store.rows("SELECT id, description, starters FROM bots")}
        assert rows["fms"]["description"] == store.BOT_TEXT["fms"][0]
        assert json.loads(rows["fms"]["starters"]) == store.BOT_TEXT["fms"][1]
        assert rows[store.DEFAULT_BOT]["description"] == "Our own words"
    finally:
        store.execute("UPDATE bots SET description=%s WHERE id=%s", (store.BOT_TEXT[store.DEFAULT_BOT][0], store.DEFAULT_BOT))
