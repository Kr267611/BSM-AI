"""The agent loop with the sheet-edit tools: card from the saved plan, locked input, refusals (needs Postgres)."""
import asyncio
import re

import pytest

from app import google_login, mcp_hub, orchestrator, sheet_edit, store, tools
from app.llm.base import LLMResult, ToolCall, Usage
from tests.sheet_fakes import FakeSheetIO
from tests.test_fallback import agent  # noqa: F401  (fixture)

pytestmark = pytest.mark.db
WHO = "staff@example.com"


class Script:
    """Preview, then apply the plan id the preview returned, then a short answer."""

    def __init__(self):
        self.calls = 0

    async def complete(self, model, system, messages, tools_, effort="medium"):
        self.calls += 1
        self.offered = [t.name for t in tools_]
        if self.calls == 1:
            call = ToolCall("t1", "sheet_edit_preview", {"spreadsheet": "Sample Scoring", "changes": [
                {"rows": {"match": {"Name": "Asha"}}, "set": {"Score": "82"}}]})
            return LLMResult("", [call], Usage(), "tool_use", "model-a")
        if self.calls == 2:
            text = str(messages)
            plan_id = re.search(r"plan_id\W+([0-9a-f]{12})", text).group(1)
            return LLMResult("", [ToolCall("t2", "sheet_edit_apply", {"plan_id": plan_id})], Usage(), "tool_use", "model-a")
        return LLMResult("ho gaya", [], Usage(), "end", "model-a")


@pytest.fixture
def setup(agent, monkeypatch):  # noqa: F811
    store.init()
    io = FakeSheetIO()
    script = Script()
    agent["pa"] = script
    monkeypatch.setattr(sheet_edit, "IO", io)
    monkeypatch.setattr(google_login, "drive_connected", lambda email: email == WHO)
    monkeypatch.setattr(tools, "enabled_tools", lambda plugins, email: list(tools.SHEET_TOOLS.values()))
    yield io, script
    store.execute("DELETE FROM sheet_plans WHERE user_email IN (%s, '')", (WHO,))
    store.execute("DELETE FROM sheet_changes WHERE user_email=%s", (WHO,))


def drive(decision="approve", edited=None, who=WHO):
    events = []

    async def go():
        async for ev in orchestrator.run("fallback-test", "Asha ka score 82 kar do", user_email=who):
            events.append(ev)
            if ev["type"] == "approval_required":
                orchestrator.resolve_approval(ev["approval_id"], decision, edited)
    asyncio.run(go())
    return events


def test_approval_event_carries_card_from_saved_plan(setup):
    io, _ = setup
    events = drive()
    card = next(e for e in events if e["type"] == "approval_required")["card"]
    assert card["rows"][0]["after"] == "82" and card["rows"][0]["key"] == "Asha" and card["count"] == 1
    assert io.cell("Sheet1!B2") == "82"


def test_edited_input_ignored_for_apply(setup):
    io, _ = setup
    drive(edited={"plan_id": "000000000000"})
    assert io.cell("Sheet1!B2") == "82"


def test_reject_writes_nothing(setup):
    io, _ = setup
    events = drive(decision="reject")
    assert io.cell("Sheet1!B2") == "75" and io.set_calls == 0
    assert store.rows("SELECT status FROM sheet_plans WHERE user_email=%s", (WHO,))[0]["status"] == "rejected", events
    assert any(e["type"] == "approval_result" and e["decision"] == "reject" for e in events)


def test_password_login_gets_no_card(setup):
    io, _ = setup
    events = drive(who="")
    assert not any(e["type"] == "approval_required" for e in events)
    res = [e for e in events if e["type"] == "tool_result"][-1]["result"]
    assert res["status"] == "not_allowed" and res["message"] == sheet_edit.NEED_GOOGLE
    assert io.set_calls == 0


def test_old_write_tools_not_offered(setup, monkeypatch):
    _, script = setup
    monkeypatch.setattr(tools, "enabled_tools", lambda plugins, email: [*tools.SHEET_TOOLS.values(), *mcp_hub.agent_tools()])
    drive()
    assert "sheet_edit_preview" in script.offered
    assert not set(script.offered) & mcp_hub.AGENT_HIDDEN


def test_sheet_tools_follow_drive_plugin():
    assert all(t.plugin == "mcp_gdrive" for t in tools.SHEET_TOOLS.values())
    apply_tool = tools.SHEET_TOOLS["sheet_edit_apply"]
    assert apply_tool.needs_approval and apply_tool.fixed_input and apply_tool.card
    assert not tools.SHEET_TOOLS["sheet_edit_preview"].needs_approval


def _mentions_hidden(text: str) -> set[str]:
    return {name for name in mcp_hub.AGENT_HIDDEN if name in text or name.split("__")[1] in text}


def test_sheet_prompt_points_to_preview_not_hidden_tools(monkeypatch):
    from app import drive_sync
    monkeypatch.setattr(drive_sync, "statuses", lambda: {"sheet_fms": {
        "columns": [{"name": "doer", "type": "TEXT", "header": "Doer", "letter": "B"}], "synced_at": 0,
        "spreadsheet": "FMS - Order Flow", "tab": "FMS", "rows": 3, "spreadsheet_id": "sample-fms"}})
    text = drive_sync.prompt_section()
    assert not _mentions_hidden(text) and "sheet_edit_preview" in text


def test_fms_bot_told_to_use_preview_even_if_saved_with_old_text():
    store.init()
    store.execute("UPDATE bots SET instructions=%s WHERE id='fms'", (store.OLD_FMS_INSTRUCTIONS,))
    store.init()
    text = store.rows("SELECT instructions FROM bots WHERE id='fms'")[0]["instructions"]
    assert not _mentions_hidden(text) and "sheet_edit_preview" in text
    assert not _mentions_hidden(store.FMS_INSTRUCTIONS)
