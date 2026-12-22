"""Chat follows the same access: which tools are offered, and what happens when access changes mid-answer (needs Postgres)."""

import asyncio
import uuid

import pytest
from conftest import give_access
from test_access_rules import LATE, two, who  # noqa: F401  (fixtures)
from test_fallback import agent  # noqa: F401  (fixture: fake models)

from app import access, attached_sheets, auth, departments, mcp_hub, office_pc, orchestrator, sheet_edit, store, tools
from app.access import Person
from app.errors import ToolInputError
from app.llm.base import LLMResult, ToolCall, ToolSpec, Usage

pytestmark = pytest.mark.db
CHAT, DATA = {"chat": "view"}, {"chat": "view", "company_data": "view"}


@pytest.fixture
def as_person(client):
    start = access.CURRENT.set(access.FULL)
    yield lambda modules, departments=(), email="": access.CURRENT.set(Person(email, False, modules, tuple(departments)))
    access.CURRENT.reset(start)


def fake(name, plugin, calls, approval=False):
    async def run(args):
        calls.append((name, args))
        return {"ok": True}
    return tools.Tool(ToolSpec(name, name, {"type": "object", "properties": {}}), run=None, arun=run, plugin=plugin,
                      needs_approval=approval)


def names():
    return {t.spec.name for t in tools.enabled_tools()}


def test_tools_follow_modules(as_person, monkeypatch):
    calls = []
    monkeypatch.setattr(office_pc, "agent_tools", lambda email="": [fake("pc_mine", "computer", calls), fake("pc_office", "pc_1", calls)])
    monkeypatch.setattr(tools.chrome_link, "agent_tools", lambda email: [fake("chrome_start", "chrome", calls)])
    monkeypatch.setattr(tools.google_login, "drive_connected", lambda email: True)
    real = store.rows
    monkeypatch.setattr(store, "rows", lambda q, p=None: [{"id": i} for i in ("warehouse", "docs", "whatsapp", "mcp_gdrive",
                        "drive_edit", "chrome", "computer", "pc_1")] if q.startswith("SELECT id FROM plugins") else real(q, p))

    def offered():
        return {t.spec.name for t in tools.enabled_tools(None, "a@x.in")}

    company = {"sql_query", "sql_list_tables", "docs_search", "wa_send", "attached_sheet_total", "sheet_edit_preview", "pc_office"}
    as_person(CHAT)
    got = offered()
    assert not got & company and not got & {"pc_mine", "chrome_start", "mydrive_change_apply", "fms_scores"}
    assert {"mydrive_read", "skill_read"} <= got  # their own Drive and the company's skills stay
    as_person(DATA)
    assert company <= offered() and "pc_mine" not in offered()
    as_person({**CHAT, "computer": "view", "chrome": "view", "drive_changes": "edit"})
    assert {"pc_mine", "chrome_start", "mydrive_change_apply", "mydrive_sheet_edit_apply"} <= offered()
    as_person({**CHAT, "drive_changes": "view"})
    assert "mydrive_change_apply" not in offered()


class Script:
    """Asks for the given tools, one answer per list, then says 'done'."""
    def __init__(self, *rounds):
        self.rounds, self.seen = list(rounds), []

    async def complete(self, model, system, messages, specs, **_):
        self.seen.append((system, messages))
        calls = self.rounds.pop(0) if self.rounds else []
        return LLMResult("" if calls else "done", [ToolCall(f"c{i}", n, {}) for i, n in enumerate(calls)], Usage(),
                         "tool_use" if calls else "end", "model-a")


@pytest.fixture
def chat(client, agent, monkeypatch):  # noqa: F811
    email = f"c{uuid.uuid4().hex[:8]}@bhaskarsilkmills.in"
    give_access([email], DATA)
    calls = []

    def run(script, tool_list, on_event=lambda ev: None):
        agent["pa"] = script
        monkeypatch.setattr(tools, "enabled_tools", lambda plugins, e: tool_list)

        async def go():
            out = []
            async for ev in orchestrator.run("fallback-test", "q", user_email=email, person=access.person(email)):
                out.append(ev)
                on_event(ev)
            return out
        return asyncio.run(go())

    run.email, run.calls = email, calls
    yield run
    store.execute("DELETE FROM accounts WHERE email=%s", (email,))


def test_disabled_between_tools_stops_the_answer(chat):
    def on_event(ev):
        if ev["type"] == "tool_result":
            access.update(chat.email, active=False, by="x")
    events = chat(Script(["one", "two"], ["two"]), [fake("one", "docs", chat.calls), fake("two", "docs", chat.calls)], on_event)
    assert [c[0] for c in chat.calls] == ["one"]
    assert next(e["text"] for e in events if e["type"] == "answer") == orchestrator.ACCESS_ENDED
    assert events[-1]["type"] == "done"


def test_module_taken_away_between_tools(chat):
    def on_event(ev):
        if ev["type"] == "tool_result":
            access.update(chat.email, modules=CHAT, by="x")
    events = chat(Script(["one"], ["two"]), [fake("one", "docs", chat.calls), fake("two", "docs", chat.calls)], on_event)
    assert [c[0] for c in chat.calls] == ["one"]
    last = [e for e in events if e["type"] == "tool_result"][-1]
    assert last["result"]["message"] == tools.LOST_ACCESS
    assert next(e["text"] for e in events if e["type"] == "answer") == "done"


def test_access_lost_while_card_is_open(chat):
    def on_event(ev):
        if ev["type"] == "approval_required":
            access.update(chat.email, modules=CHAT, by="x")
            assert orchestrator.resolve_approval(ev["approval_id"], "approve", by=chat.email)
    chat(Script(["send"]), [fake("send", "whatsapp", chat.calls, approval=True)], on_event)
    assert chat.calls == []


def test_only_the_asker_can_approve(client, chat):
    def H(email):
        return {"authorization": "Bearer " + auth.make_token(email)[0]}

    def on_event(ev):
        if ev["type"] == "approval_required":
            url = f"/api/approvals/{ev['approval_id']}"
            fut, asker = orchestrator.PENDING[ev["approval_id"]]
            assert asker == chat.email
            assert client.post(url, json={"decision": "approve"}, headers=H("ramesh@bhaskarsilkmills.in")).status_code == 404
            assert not fut.done()
            assert orchestrator.resolve_approval(ev["approval_id"], "approve", by=chat.email)
    chat(Script(["send"]), [fake("send", "whatsapp", chat.calls, approval=True)], on_event)
    assert [c[0] for c in chat.calls] == ["send"]


# ---- FMS -------------------------------------------------------------------------------

def test_fms_scores_only_own_departments(as_person, two):  # noqa: F811
    mine, other = two
    ask = tools.FMS_TOOLS["fms_scores"].run
    as_person({**DATA, "fms": "view"}, [mine["dept"]])
    assert "fms_scores" in names()
    assert [d["department"] for d in ask({})["departments"]] == [mine["name"]]
    jobs = ask({"show": "jobs"})
    assert jobs["department"] == mine["name"] and jobs["jobs"] == 1 and jobs["rows"][0]["doer"] == f"Doer {mine['name']}"
    assert ask({"department": mine["name"], "week": LATE.isoformat()})["doers"][0]["planned"] == 1
    for args in ({"department": other["name"]}, {"department": other["name"], "show": "jobs"}):
        with pytest.raises(ToolInputError) as e:
            ask(args)
        assert mine["name"] in str(e.value) and other["name"] not in str(e.value)
    as_person(DATA)
    assert "fms_scores" not in names()
    with pytest.raises(ToolInputError):
        ask({})
    as_person({**DATA, "fms": "view"}, ["*"])
    assert "fms_scores" in names()  # Ask FMS: everyone with FMS gets the FMS tools


def test_system_skill_hidden(as_person, two):  # noqa: F811
    mine, other = (departments.skill_id(x["sys"]) for x in two)
    bot = store.get_bot(None)
    as_person({**DATA, "fms": "view"}, [two[0]["dept"]])
    section = orchestrator._skills_section(bot)
    assert mine in section and other not in section and "- fms:" in section
    assert tools.skill_read({"skill": mine})["text"] == "c"
    with pytest.raises(ToolInputError) as e:
        tools.skill_read({"skill": other})
    assert f"{other}," not in str(e.value) and not str(e.value).endswith(other)


@pytest.fixture
def fms_sheet(two):  # noqa: F811
    store.execute("UPDATE dept_systems SET spreadsheet_id='FMS-SHEET-1' WHERE id=%s", (two[1]["sys"],))
    return two


def test_fms_sheet_closed_through_shared_drive(as_person, fms_sheet, monkeypatch):
    mine, other = fms_sheet
    read, total = fake("gdrive__sheet_read", "mcp_gdrive", []), tools.ATTACHED_TOOLS["attached_sheet_total"]
    store.execute("INSERT INTO sheet_plans (plan_id, spreadsheet_id) VALUES ('p-fms', 'FMS-SHEET-1')")
    ways = [(read, {"spreadsheet_id": "FMS-SHEET-1"}), (read, {"file_id": "https://docs.google.com/spreadsheets/d/FMS-SHEET-1/edit"}),
            (total, {"spreadsheet_id": "FMS-SHEET-1"}), (tools.SHEET_TOOLS["sheet_edit_apply"], {"plan_id": "p-fms"})]
    try:
        for modules, depts, closed in ((DATA, [], True), ({**DATA, "fms": "view"}, [mine["dept"]], True),
                                       ({**DATA, "fms": "view"}, [other["dept"]], False)):
            as_person(modules, depts)
            for tool, args in ways:
                assert (tools.refusal(tool, args, access.CURRENT.get()) == tools.FMS_SHEET_CLOSED) is closed
            assert tools.refusal(read, {"spreadsheet_id": "ANOTHER"}, access.CURRENT.get()) is None

        class IO:
            async def find(self, name):
                return [{"id": "FMS-SHEET-1", "name": name}]

            async def tabs(self, sid):
                raise AssertionError("must not be opened")
        as_person(DATA)
        sheet_edit.RUN.set({"run_id": "r", "previews": 0})
        out = asyncio.run(sheet_edit.preview({"spreadsheet": "Order FMS", "changes": []}, IO()))
        assert out["status"] == "not_allowed"
        monkeypatch.setattr(mcp_hub, "call", IO().tabs)
        text = asyncio.run(attached_sheets.prompt_section([{"id": "FMS-SHEET-1", "name": "Order FMS", "source": "shared"}]))
        assert "no access to this sheet" in text
    finally:
        store.execute("DELETE FROM sheet_plans WHERE plan_id='p-fms'")


def test_system_list_sheet_closed(as_person):
    before = departments.master()
    departments._save_master({"spreadsheet_id": "LIST-1"})
    try:
        as_person({**DATA, "fms": "edit"}, ["d1"])
        assert departments.sheet_closed_to(access.CURRENT.get(), "LIST-1")
        as_person({**DATA, "fms": "edit"}, ["*"])
        assert not departments.sheet_closed_to(access.CURRENT.get(), "LIST-1")
    finally:
        store.set_setting(departments.MASTER_KEY, before)


def test_picker_hides_what_they_cannot_open(as_person, fms_sheet, monkeypatch):
    async def call(server, tool, args, timeout=0):
        return {"files": [{"id": i, "name": i, "type": "Google Sheet"} for i in ("FMS-SHEET-1", "OPEN-1")]}
    monkeypatch.setattr(mcp_hub, "call", call)

    def ids():
        out = asyncio.run(attached_sheets.picker(""))
        assert "error" not in out
        return [s["id"] for s in out["sheets"]]
    as_person(CHAT)
    assert ids() == []
    as_person(DATA)
    assert ids() == ["OPEN-1"]
    as_person({**DATA, "fms": "view"}, ["*"])
    assert sorted(ids()) == ["FMS-SHEET-1", "OPEN-1"]


def test_report_run_never_has_fms(client, who, monkeypatch):  # noqa: F811
    seen = []

    async def run(*a, person=None, **k):
        seen.append(person)
        yield {"type": "answer", "text": "ok"}
        yield {"type": "done"}
    monkeypatch.setattr(orchestrator, "run", run)
    store.execute("INSERT INTO reports VALUES ('r-sys','R','q','Daily 09:00','x',1,NULL,NULL)")
    try:
        H = who({"reports": "edit", "company_data": "view", "fms": "view"}, ["*"])
        assert client.post("/api/reports/r-sys/run", headers=H).status_code == 200
        assert seen == [access.SYSTEM]
    finally:
        store.execute("DELETE FROM reports WHERE id='r-sys'")


# ---- safe by default ----------------------------------------------------------------------

def test_nobody_by_default():
    import contextvars
    who = contextvars.Context().run(access.CURRENT.get)
    assert not who.admin and not who.modules and access.sql_level(who) is None


def test_download_uses_the_callers_access(client, who):  # noqa: F811
    """CSV of an old answer: the SQL runs as the person asking now, not as anyone else."""
    H = who({"chat": "view", "company_data": "view"})
    conv, _ = store.ensure_conversation(None, "q", None, who.email)

    def csv(sql):
        mid = store.add_message(conv, "assistant", "a", {"steps": [{"type": "tool_call", "id": "s1", "name": "sql_query", "input": {"sql": sql}}]})
        return client.get(f"/api/exports/csv?message={mid}&step=s1", headers=H).status_code
    assert csv("SELECT 1 AS n") == 200 and csv("SELECT * FROM dept_weekly_scores") == 400
    who({"chat": "view"})
    assert csv("SELECT 1 AS n") == 400


def test_prompt_says_what_is_missing(as_person, two):  # noqa: F811
    before = store.get_setting("sheet_syncs", [])
    store.execute("UPDATE dept_systems SET spreadsheet_id='FMS-SHEET-1' WHERE id=%s", (two[1]["sys"],))
    store.set_setting("sheet_syncs", before + [{"table": "sheet_secret_fms", "spreadsheet_id": "FMS-SHEET-1", "tab": "T"}])
    store.set_setting("sheet_sync_status", {**(store.get_setting("sheet_sync_status", {}) or {}), "sheet_secret_fms": {
        "spreadsheet": "Secret FMS", "tab": "T", "rows": 1, "columns": [{"name": "lot", "type": "TEXT", "header": "Lot", "letter": "A", "text_copy": False}], "synced_at": 1, "error": ""}})
    departments.refresh_grants()
    try:
        bot = store.get_bot(None)
        as_person(CHAT)
        text = orchestrator.system_prompt(bot)
        assert orchestrator.NO_COMPANY_DATA in text and "warehouse" not in text and "sheet_secret_fms" not in text
        as_person({**DATA, "fms": "view"}, [two[0]["dept"]])
        text = orchestrator.system_prompt(bot)
        assert orchestrator.FMS_LIMITED in text and "po_lines" in text and "sheet_secret_fms" not in text
        as_person(DATA)
        text = orchestrator.system_prompt(bot)
        assert orchestrator.NO_FMS in text and "sheet_secret_fms" not in text
        as_person({**DATA, "fms": "view"}, ["*"])
        text = orchestrator.system_prompt(bot)
        assert not any(x in text for x in (orchestrator.NO_FMS, orchestrator.FMS_LIMITED, orchestrator.NO_COMPANY_DATA))
    finally:
        store.set_setting("sheet_syncs", before)
        departments.refresh_grants()
