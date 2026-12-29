"""What Claude has already read must stay readable from its cache (5% of the price): the next request of a chat has to begin
with the previous one, byte for byte. These tests run whole questions through the agent with the real Claude provider and
a fake client, and compare what was sent. No real API calls."""

import asyncio
import json
import time

import pytest

from app import access, catalog, config, drive_sync, orchestrator, router, store, tools
from app.llm.base import PERSONAL, Usage
from tests.test_claude_tools import provider, reply

pytestmark = pytest.mark.db

CHAT = "cache-test"
OPUS, SONNET, HAIKU = "claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"
HOUR = {"type": "ephemeral", "ttl": "1h"}
SHORT = {"type": "ephemeral"}
TAB = {"id": 5, "url": "https://example.com/orders", "title": "Orders"}


def table(at=0.0, rows=900, columns=None):
    return {"spreadsheet": "Orders 2026", "spreadsheet_id": "SAMPLE-SHEET-ID", "tab": "Main", "rows": rows, "synced_at": at,
            "error": "", "columns": columns or [
                {"name": "order_no", "header": "Order No", "letter": "A", "type": "TEXT", "text_copy": False},
                {"name": "planned", "header": "Planned", "letter": "B", "type": "DATE", "text_copy": False},
                {"name": "actual", "header": "Actual", "letter": "C", "type": "DATE", "text_copy": True},
                {"name": "col_d", "header": "मात्रा", "letter": "D", "type": "NUMERIC", "text_copy": False}]}


@pytest.fixture
def claude(monkeypatch):
    """ask(text, ...) asks one question; .sent has every request to Claude."""
    p = provider(reply([{"type": "thinking", "thinking": "", "signature": "s"}, {"type": "text", "text": "ok"}]))
    p.streams = False
    state = {"model": OPUS, "complex": False, "intent": "data"}

    async def classify(text, conv_id, chosen=False):
        return {"intent": state["intent"], "complex": state["complex"], "by": "rules"}

    monkeypatch.setattr(router, "classify", classify)
    monkeypatch.setattr(router, "pick_model", lambda choice, route, **k: (catalog.find(state["model"]), "test"))
    monkeypatch.setattr(orchestrator, "get_provider", lambda name: p)
    monkeypatch.setattr(orchestrator, "_restore_history", lambda conv_id: [])
    monkeypatch.setattr(store, "month_spend_inr", lambda: 0)
    monkeypatch.setattr(store, "record_usage", lambda *a, **k: None)
    monkeypatch.setattr(drive_sync, "statuses", lambda: {"sheet_orders": table(100.0)})

    def ask(text="total batao", name="Asha", email="asha@example.com", conv=CHAT, **kw):
        for k in ("model", "complex", "intent"):
            if k in kw:
                state[k] = kw.pop(k)
        n = len(p.client.calls)

        async def go():
            return [ev async for ev in orchestrator.run(conv, text, "auto", None, name, email, person=access.FULL, **kw)]
        events = asyncio.run(go())
        assert not [e for e in events if e["type"] == "error"], events
        return p.client.calls[n:]
    ask.client = p.client
    yield ask
    for d in (orchestrator.HISTORY, orchestrator.LAST_CALL):
        for conv in (CHAT, CHAT + "2"):
            d.pop(conv, None)


def read(call) -> list[str]:
    """The request in the order Claude reads it."""
    out = [json.dumps(t, sort_keys=True) for t in call.get("tools", []) if not t.get("defer_loading")]
    out += [b["text"] for b in call["system"]] + [call["output_config"]["effort"]]
    for m in call["messages"]:
        body = [{"type": "text", "text": m["content"]}] if isinstance(m["content"], str) else m["content"]
        out += [m["role"] + json.dumps(b, sort_keys=True, ensure_ascii=False) for b in body]
        if m.get("output_config"):
            out.append(json.dumps(m["output_config"]))
    return out


def goes_on(first, second) -> bool:
    a, b = read(first), read(second)
    return b[:len(a)] == a and len(b) > len(a)


# ---- the same chat ---------------------------------------------------------------------------------------

def test_a_sheet_sync_between_two_questions_changes_nothing(claude, monkeypatch):
    (one,) = claude()
    monkeypatch.setattr(drive_sync, "statuses", lambda: {"sheet_orders": table(time.time(), rows=912)})
    (two,) = claude("aur batao")
    assert goes_on(one, two)


def test_a_harder_question_does_not_start_the_chat_over(claude):
    (one,) = claude()
    (two,) = claude("poora analysis karo", complex=True)
    (three,) = claude("thanks", complex=False, intent="chat")
    assert goes_on(one, two) and goes_on(two, three)
    assert {c["output_config"]["effort"] for c in (one, two, three)} == {"medium"}
    levels = [m["output_config"]["effort"] for m in three["messages"] if m["role"] == "system"]
    assert levels == ["high", "low"]
    assert all(m["content"] == [] for m in three["messages"] if m["role"] == "system")
    # The new level comes before the question it is for, as in Anthropic's own example.
    roles = [m["role"] for m in three["messages"]]
    assert roles == ["user", "assistant", "system", "user", "assistant", "system", "user"]
    assert orchestrator_beta(two) and not orchestrator_beta(one)


def orchestrator_beta(call) -> bool:
    return "mid-conversation-output-config-2026-07-01" in call["betas"]


def test_effort_stays_the_same_until_a_question_needs_another(claude):
    claude("poora analysis karo", complex=True)
    (two,) = claude("aur gehra", complex=True)
    (three,) = claude("total?", complex=False)
    # A chat that starts with a hard question is at "high" from the start: raising the effort later works less surely.
    assert two["output_config"] == three["output_config"] == {"effort": "high"}
    assert [m["role"] for m in two["messages"]] == ["user", "assistant", "user"]
    assert goes_on(two, three) and three["messages"][-2]["output_config"] == {"effort": "medium"}


def test_haiku_too_but_sonnet_keeps_effort_on_the_request(claude):
    """A question Sonnet declines can go on to Sonnet 5, which refuses messages with the role "system"."""
    (h,) = claude("hi", model=HAIKU, intent="chat")
    assert h["output_config"] == {"effort": "medium"} and h["messages"][0]["role"] == "system"
    (s,) = claude("poora analysis karo", model=SONNET, complex=True)
    assert s["output_config"] == {"effort": "high"}
    assert not any(m["role"] == "system" for m in s["messages"]) and not orchestrator_beta(s)


def test_the_open_tab_comes_with_the_question(claude, monkeypatch):
    monkeypatch.setattr(orchestrator.chrome_link, "why_off", lambda *a: orchestrator.chrome_link.OFF_SWITCH)
    (one,) = claude()
    (two,) = claude("is page pe kya hai", tab=TAB)
    (three,) = claude("aur?", tab=TAB)
    (four,) = claude("theek")
    assert goes_on(one, two) and goes_on(two, three) and goes_on(three, four)
    said = [str(c["messages"][-1]["content"]) for c in (one, two, three, four)]
    assert "Chrome control is turned off" in said[1] and "is page pe kya hai" in said[1]
    assert said[2] == "aur?"  # told once, not again
    assert "no longer" in said[3] and "theek" in said[3]
    assert said[0] == "total batao"
    assert not any("Chrome control is turned off" in b["text"] for c in (one, two, three, four) for b in c["system"])


def test_an_attached_sheet_comes_with_the_question(claude, monkeypatch):
    async def section(sheets, email=""):
        return f"\nATTACHED {sheets[0]['name']}\n" if sheets else ""
    monkeypatch.setattr(orchestrator.attached_sheets, "prompt_section", section)
    (one,) = claude(sheets=[{"id": "A", "name": "Sales"}])
    (two,) = claude("aur", sheets=[{"id": "A", "name": "Sales"}])
    (three,) = claude("isme", sheets=[{"id": "B", "name": "Stock"}])
    assert goes_on(one, two) and goes_on(two, three)
    assert "ATTACHED Sales" in str(one["messages"][-1]) and "ATTACHED" not in str(two["messages"][-1])
    assert "ATTACHED Stock" in str(three["messages"][-1]) and "Sales" not in str(three["messages"][-1])


def test_other_models_read_the_note_too():
    from app.llm.base import user_text
    text = user_text({"role": "user", "content": "total?", "note": "ATTACHED Sales"})
    assert "ATTACHED Sales" in text and text.endswith("total?")
    assert user_text({"role": "user", "content": "total?"}) == "total?"
    assert "no longer" in user_text({"role": "user", "content": "total?", "note": ""})


# ---- new chats and other people ------------------------------------------------------------------------------

def test_people_with_the_same_access_share_the_instructions(claude):
    (one,) = claude()
    (two,) = claude(name="Ravi", email="ravi@example.com", conv=CHAT + "2")
    marked = [i for i, b in enumerate(one["system"]) if "cache_control" in b]
    assert len(marked) == 1 and one["system"][marked[0]]["cache_control"] == HOUR
    assert one["system"][:marked[0] + 1] == two["system"][:marked[0] + 1]
    shared = "".join(b["text"] for b in one["system"][:marked[0] + 1])
    own = "".join(b["text"] for b in one["system"][marked[0] + 1:])
    assert "sheet_orders" in shared and "Asha" not in shared and "Asha" in own and "Aaj ki date" in own


def test_own_memory_and_name_come_after_what_is_shared(claude):
    shared, _, own = orchestrator.system_prompt(None, "Asha", False, "asha@example.com").partition(PERSONAL)
    assert "Asha" in own and "Is user ki apni yaad" in own and "Aaj ki date" in own
    assert "Verified queries" in shared and "Asha" not in shared


def test_the_long_cache_can_be_switched_off(claude, monkeypatch):
    monkeypatch.setattr(config, "CLAUDE_LONG_CACHE", False)
    (one,) = claude()
    assert [b["cache_control"] for b in one["system"] if "cache_control" in b] == [SHORT]


# ---- breaks -------------------------------------------------------------------------------------------------

def earlier(seconds, tokens=10_000):
    orchestrator.LAST_CALL[CHAT] = (time.time() - seconds, tokens)


def test_a_chat_with_a_break_is_kept_for_an_hour_from_then_on(claude):
    (one,) = claude()
    (two,) = claude("aur")
    assert one["cache_control"] == two["cache_control"] == SHORT  # quick questions: the cheaper cache
    earlier(11 * 60)
    (three,) = claude("ab?")
    (four,) = claude("phir?")
    assert three["cache_control"] == four["cache_control"] == HOUR
    assert goes_on(two, three) and goes_on(three, four)


def test_after_hours_the_short_cache_stays(claude):
    claude()
    earlier(3 * 3600)
    (two,) = claude("aur")
    assert two["cache_control"] == SHORT


def big(n):
    return [{"role": "user", "content": f"q{n}", "effort": "medium"},
            {"role": "assistant", "text": "", "tool_calls": [], "raw": {"provider": "anthropic", "content": [
                {"type": "tool_use", "id": f"t{n}", "name": "sql_query", "input": {}}]}},
            {"role": "tool", "results": [
                {"id": f"t{n}", "name": "sql_query", "content": f"row{n} " * 2000, "is_error": False},
                {"id": f"p{n}", "name": "chrome_screenshot", "is_error": False, "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "x" * 5000}},
                    {"type": "text", "text": "800x600"}]}]},
            {"role": "assistant", "text": f"a{n}", "tool_calls": [], "raw": None}]


def results(n):
    return orchestrator.HISTORY[CHAT][4 * n + 2]["results"]


def test_old_results_are_shortened_when_the_cache_is_gone_anyway(claude):
    orchestrator.HISTORY[CHAT] = big(0) + big(1)
    earlier(600)
    claude("aur")
    old, last = results(0), results(1)
    assert len(old[0]["content"]) < 2500 and old[0]["content"].startswith("row0") and "run the tool again" in old[0]["content"]
    assert len(last[0]["content"]) > 9000  # the question before this one: it may be about these rows
    assert not any(b["type"] == "image" for r in old + last for b in (r["content"] if isinstance(r["content"], list) else []))
    assert orchestrator.HISTORY[CHAT][3]["text"] == "a0"  # answers stay whole
    before = json.dumps(orchestrator.HISTORY[CHAT][:4])
    earlier(4000)
    claude("aur")
    assert json.dumps(orchestrator.HISTORY[CHAT][:4]) == before  # not cut a second time


def test_a_running_chat_is_not_touched(claude):
    orchestrator.HISTORY[CHAT] = big(0) + big(1)
    earlier(60)
    claude("aur")
    assert len(results(0)[0]["content"]) > 9000 and results(0)[1]["content"][0]["type"] == "image"


def test_a_very_long_chat_is_shortened_even_without_a_break(claude):
    orchestrator.HISTORY[CHAT] = big(0) + big(1)
    earlier(60, tokens=orchestrator.LONG_CHAT + 1)
    claude("aur")
    assert len(results(0)[0]["content"]) < 2500 and len(results(1)[0]["content"]) > 9000


def test_a_deleted_chat_leaves_nothing_behind(claude):
    claude()
    assert CHAT in orchestrator.HISTORY and CHAT in orchestrator.LAST_CALL
    orchestrator.forget(CHAT)
    assert CHAT not in orchestrator.HISTORY and CHAT not in orchestrator.LAST_CALL


# ---- the sheet tables --------------------------------------------------------------------------------------------

def test_columns_are_listed_in_the_order_of_the_sheet_without_repeating_headings(monkeypatch):
    monkeypatch.setattr(drive_sync, "statuses", lambda: {"sheet_orders": table()})
    text = drive_sync.prompt_section()
    assert 'order_no, planned DATE, actual DATE, col_d NUMERIC ["मात्रा"]' in text
    assert "SAMPLE-SHEET-ID" in text and "Orders 2026" in text and "900" not in text
    line = lambda name, header: drive_sync._column_line({"name": name, "header": header, "type": "TEXT"})  # noqa: E731
    assert line("planned_2", "Planned") == "planned_2" and line("col_g", "") == "col_g"
    assert line("c_1st_check", "1st Check") == 'c_1st_check ["1st Check"]'


def test_many_wide_sheets_leave_their_columns_to_sql_describe(monkeypatch):
    wide = [{"name": f"stage_{i}_actual", "header": f"Stage {i} Actual", "letter": "A", "type": "DATE", "text_copy": False}
            for i in range(60)]
    monkeypatch.setattr(drive_sync, "statuses", lambda: {f"sheet_{n:02}": table(columns=wide) for n in range(40)})
    text = drive_sync.prompt_section()
    assert len(text) < drive_sync.COLUMNS_CHARS + 40 * 200
    assert all(f"sheet_{n:02}" in text for n in range(40))  # every table is still named
    assert "stage_5_actual" in text and "sql_describe" in text


def test_results_say_when_the_sheet_was_read(monkeypatch):
    monkeypatch.setattr(drive_sync, "statuses", lambda: {"sheet_orders": table(1_798_500_000.0)})
    note = drive_sync.read_note("SELECT count(*) FROM sheet_orders o JOIN parties p ON true")
    assert note == {"sheet_orders": {"sheet": "Orders 2026 / Main", "rows": 900, "read_at": "29/12 04:50"}}
    assert drive_sync.read_note("SELECT 1 FROM parties") == {}
    assert drive_sync.read_note("SELECT 1 FROM sheet_orders_old") == {}


def test_sql_tools_carry_that_note(monkeypatch):
    monkeypatch.setattr(drive_sync, "statuses", lambda: {"sheet_orders": table(1_798_500_000.0)})
    with store.db.connection() as con:
        con.execute("CREATE TABLE IF NOT EXISTS warehouse.sheet_orders (sheet_row INTEGER, order_no TEXT, col_d NUMERIC)")
        store.db.grant_table(con, "sheet_orders")
    try:
        assert tools.sql_query({"sql": "SELECT count(*) AS n FROM sheet_orders"})["sheets"]["sheet_orders"]["rows"] == 900
        assert "sheets" not in tools.sql_query({"sql": "SELECT 1 AS n"})
        d = tools.sql_describe({"table": "sheet_orders"})
        assert {"name": "col_d", "type": "numeric", "heading": "मात्रा", "letter": "D"} in d["columns"]
        assert d["sheets"]["sheet_orders"]["read_at"]
    finally:
        with store.db.connection() as con:
            con.execute("DROP TABLE warehouse.sheet_orders")


# ---- the price -----------------------------------------------------------------------------------------------------

def test_an_hour_long_cache_costs_twice_the_input_price():
    opus = catalog.find(OPUS)
    short = catalog.cost_inr(opus, 0, 0, 0, 1_000_000)
    mixed = catalog.cost_inr(opus, 0, 0, 0, 1_000_000, cache_write_1h=1_000_000)
    assert short == round(5 * config.USD_INR, 4) and mixed == round(8 * config.USD_INR, 4)


def test_the_provider_counts_both_kinds():
    p = provider(reply([{"type": "text", "text": "ok"}], usage={
        "cache_creation_input_tokens": 700, "cache_creation": {"ephemeral_5m_input_tokens": 200, "ephemeral_1h_input_tokens": 500}}))
    res = asyncio.run(p.complete(OPUS, "rules", [{"role": "user", "content": "hi"}], []))
    assert (res.usage.cache_write_tokens, res.usage.cache_write_1h_tokens) == (700, 500)
    assert Usage().cache_write_1h_tokens == 0
