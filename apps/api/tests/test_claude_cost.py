"""What one question costs on Claude: the instructions are cached for every chat, and rarely used tools are loaded only
when Claude searches for them. No real API calls: the provider gets the fake client of test_claude_tools."""

import asyncio
import json

import pytest

from app import config
from app.llm import on_demand
from app.llm.base import CHANGING, ToolSpec
from tests.test_claude_tools import provider, reply

CACHE = {"type": "ephemeral"}
SEARCH = {"type": "tool_search_tool_regex_20251119", "name": "tool_search_tool_regex"}
OK = [{"type": "text", "text": "ok"}]


def spec(name, description="does it"):
    return ToolSpec(name, description, {"type": "object", "properties": {}})


TOOLS = [spec("sql_query"), spec("chrome_start"), spec("chrome_open"),
         spec("pc_ab12__open_app", "[Aapka phone: Pixel] Phone pe app kholo"),
         spec("gdrive__sheet_read", "[Google Drive] Reads a sheet"), spec("sheet_edit_preview")]


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setattr(config, "CLAUDE_CODE_EXEC", False)
    monkeypatch.setattr(config, "CLAUDE_WEB_SEARCH", False)
    monkeypatch.setattr(config, "CLAUDE_TOOL_SEARCH", True)


def send(system="rules", messages=None, tools=(), content=OK):
    p = provider(reply(content))
    res = asyncio.run(p.complete("claude-opus-5-6", system, messages or [{"role": "user", "content": "hi"}], list(tools)))
    return p.client.calls[0], res


# ---- the cache ------------------------------------------------------------------------------------

def test_instructions_are_cached_for_every_chat():
    call, _ = send()
    assert call["system"] == [{"type": "text", "text": "rules", "cache_control": CACHE}]
    assert call["cache_control"] == CACHE  # and the chat itself, as before


def test_what_changes_with_the_question_comes_after_the_cached_part(monkeypatch):
    monkeypatch.setattr(config, "CLAUDE_WEB_SEARCH", True)
    one, _ = send("rules" + CHANGING + "Open tab: orders")
    two, _ = send("rules" + CHANGING + "Open tab: stock")
    marked = [i for i, b in enumerate(one["system"]) if "cache_control" in b]
    assert len(marked) == 1
    cut = marked[0] + 1
    assert one["system"][:cut] == two["system"][:cut]
    assert [b["text"] for b in one["system"][cut:]] == ["Open tab: orders"]


def test_side_panel_tab_and_attached_sheets_are_marked_as_changing():
    from app import orchestrator
    text = orchestrator.with_changing("rules", "\nSheets: A", "\n\nTab: B")
    assert text.partition(CHANGING) == ("rules", CHANGING, "Sheets: A\n\nTab: B")
    assert orchestrator.with_changing("rules", "", "") == "rules"


# ---- tools on demand ----------------------------------------------------------------------------------

def test_rarely_used_tools_wait_for_a_search():
    call, _ = send(tools=TOOLS)
    assert call["tools"][0] == SEARCH
    waiting = {t["name"] for t in call["tools"] if t.get("defer_loading")}
    assert waiting == {"chrome_start", "chrome_open", "pc_ab12__open_app", "gdrive__sheet_read", "sheet_edit_preview"}
    assert all("cache_control" not in t for t in call["tools"])


def test_the_instructions_name_each_group_that_can_be_searched():
    call, _ = send(tools=TOOLS)
    text = call["system"][0]["text"] + call["system"][1]["text"]
    assert "'chrome_'" in text and "'pc_ab12__'" in text and "'gdrive__'" in text and "'sheet_edit_'" in text
    assert "Aapka phone: Pixel" in text and "Google Drive" in text
    assert "'mydrive_change_'" not in text  # this person does not have it


def test_no_search_when_every_tool_is_loaded():
    call, _ = send(tools=[spec("sql_query"), spec("docs_search")])
    assert [t["name"] for t in call["tools"]] == ["sql_query", "docs_search"]
    assert not any("defer_loading" in t for t in call["tools"])


def test_setting_turns_it_off(monkeypatch):
    monkeypatch.setattr(config, "CLAUDE_TOOL_SEARCH", False)
    call, _ = send(tools=TOOLS)
    assert [t["name"] for t in call["tools"]] == [t.name for t in TOOLS]
    assert not any("defer_loading" in t for t in call["tools"])
    assert len(call["system"]) == 1


def test_a_search_is_not_shown_as_code_run():
    found = [{"type": "server_tool_use", "id": "srvtoolu_1", "name": "tool_search_tool_regex", "input": {"pattern": "chrome_"}},
             result("chrome_start"), {"type": "text", "text": "ok"}]
    _, res = send(tools=TOOLS, content=found)
    assert res.notes == []


def result(*names):
    return {"type": "tool_search_tool_result", "tool_use_id": "srvtoolu_1", "content": {
        "type": "tool_search_tool_search_result", "tool_references": [{"type": "tool_reference", "tool_name": n} for n in names]}}


def history():
    raw = [{"type": "server_tool_use", "id": "srvtoolu_1", "name": "tool_search_tool_regex", "input": {"pattern": "chrome_"}},
           result("chrome_start", "chrome_open"), {"type": "text", "text": "done"}]
    return [{"role": "user", "content": "open it"},
            {"role": "assistant", "text": "done", "tool_calls": [], "raw": {"provider": "anthropic", "content": raw}},
            {"role": "user", "content": "thanks"}]


def test_found_tools_go_back_unchanged():
    h = history()
    call, _ = send(messages=h, tools=TOOLS)
    assert call["messages"][1]["content"] == h[1]["raw"]["content"]


def test_a_found_tool_that_is_gone_is_left_out():
    """Claude refuses a request that names a tool it does not get (Chrome disconnected, access taken away)."""
    h = history()
    before = json.dumps(h)
    call, _ = send(messages=h, tools=[t for t in TOOLS if t.name != "chrome_open"])
    assert call["messages"][1]["content"][1] == result("chrome_start")
    assert json.dumps(h) == before  # the chat's own copy stays


def test_old_searches_are_left_out_when_there_is_no_search_now():
    call, _ = send(messages=history(), tools=[spec("sql_query")])
    assert call["messages"][1]["content"] == [{"type": "text", "text": "done"}]


# ---- which tools wait ----------------------------------------------------------------------------------

def test_every_day_tools_are_always_loaded():
    daily = ["skill_read", "sql_list_tables", "sql_describe", "sql_query", "docs_search", "fms_scores", "fms_weak_spots",
             "mydrive_search", "mydrive_read", "mydrive_sheet_total", "memory_save", "memory_forget"]
    assert [n for n in daily if on_demand.group_of(n)] == []


def test_a_new_tool_is_loaded_unless_it_has_a_group():
    assert on_demand.group_of("something_new") is None
    assert on_demand.group_of("chrome_brand_new") == "chrome_"
    assert on_demand.group_of("myserver__do_it") == "myserver__"
