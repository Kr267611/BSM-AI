"""Report CSV / Google Sheet endpoints, the sheet tool, and Excel -> Google Sheet. Google is faked."""

import asyncio

import pytest

from app import auth, google_login, gsheets, orchestrator, router, store, tools
from app.llm.base import LLMResult, ToolCall, Usage

pytestmark = pytest.mark.db

USER = "deepak@bhaskarsilkmills.in"
OTHER = "boss@bhaskarsilkmills.in"
SQL = "SELECT g AS n, 'राम' AS party, g * 100.5 AS balance FROM generate_series(1, 3) g"
URL = "https://docs.google.com/spreadsheets/d/S1/edit"


def H(email):
    return {"authorization": "Bearer " + auth.make_token(email)[0]}


@pytest.fixture
def google(monkeypatch):
    calls = []

    def fake(email, method, url, *, json=None, data=None, headers=None):
        calls.append({"email": email, "url": url, "json": json, "data": data})
        if url.endswith("/spreadsheets"):
            return {"spreadsheetId": "S1", "spreadsheetUrl": URL,
                    "sheets": [{"properties": {"sheetId": i, "title": s["properties"]["title"]}}
                               for i, s in enumerate(json["sheets"])]}
        if "upload/drive" in url:
            return {"id": "S2", "webViewLink": "https://docs.google.com/spreadsheets/d/S2/edit"}
        return {}

    monkeypatch.setattr(gsheets, "_http", fake)
    monkeypatch.setattr(google_login, "can_create_files", lambda email: True)
    return calls


@pytest.fixture
def answer(client):
    """A saved chat answer of USER whose step ran sql_query."""
    conv, _ = store.ensure_conversation(None, "outstanding report", None, USER)
    mid = store.add_message(conv, "assistant", "ye rahi report", {"steps": [
        {"type": "tool_call", "step": 1, "id": "t1", "name": "sql_query", "input": {"sql": SQL}},
        {"type": "tool_call", "step": 1, "id": "t2", "name": "docs_search", "input": {"query": "x"}}]})
    return {"conv": conv, "message": mid}


def test_report_csv_from_saved_answer(client, answer):
    r = client.get(f"/api/exports/csv?message={answer['message']}&step=t1", headers=H(USER))
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    body = r.content
    assert body.startswith(b"\xef\xbb\xbf")
    lines = body.decode("utf-8-sig").splitlines()
    assert lines[0] == "n,party,balance" and lines[1] == "1,राम,100.5" and len(lines) == 4


def test_report_csv_only_for_own_chat(client, answer):
    r = client.get(f"/api/exports/csv?message={answer['message']}&step=t1", headers=H(OTHER))
    assert r.status_code == 404
    r = client.get(f"/api/exports/csv?message={answer['message']}&step=t2", headers=H(USER))
    assert r.status_code == 404  # not a database step


def test_report_sheet_makes_sheet(client, answer, google):
    r = client.post("/api/exports/sheet", json={"message": answer["message"], "step": "t1"}, headers=H(USER))
    assert r.status_code == 200, r.text
    assert r.json()["url"] == URL and r.json()["tabs"][0]["rows"] == 3
    assert all(c["email"] == USER for c in google)
    listed = client.get("/api/exports", headers=H(USER)).json()
    assert any(s["url"] == URL for s in listed["sheets"])
    assert not any(s["url"] == URL for s in client.get("/api/exports", headers=H(OTHER)).json()["sheets"])


def test_report_sheet_needs_google_login(client, answer, google, monkeypatch):
    monkeypatch.setattr(google_login, "can_create_files", lambda email: False)
    r = client.post("/api/exports/sheet", json={"message": answer["message"], "step": "t1"}, headers=H(USER))
    assert r.status_code == 400 and "sign in with Google again" in r.json()["detail"]


def test_to_sheet_only_for_spreadsheets(client, answer, google, monkeypatch):
    store.execute("DELETE FROM files WHERE file_id IN ('f_pdf', 'f_xl')")
    store.execute("INSERT INTO files VALUES (%s,%s,%s,%s,%s,%s)", ("f_pdf", answer["conv"], 1, "a.pdf", "application/pdf", 0))
    store.execute("INSERT INTO files VALUES (%s,%s,%s,%s,%s,%s)", ("f_xl", answer["conv"], 1, "Outstanding.xlsx",
                                                                   "application/vnd.ms-excel", 0))

    class P:
        async def download(self, file_id):
            return b"PK..", "Outstanding.xlsx", "application/vnd.ms-excel"

    from app import main
    monkeypatch.setattr(main, "has_key", lambda p: True)
    monkeypatch.setattr(main, "get_provider", lambda p: P())
    assert client.post("/api/files/f_pdf/to-sheet", headers=H(USER)).status_code == 400
    assert client.post("/api/files/f_xl/to-sheet", headers=H(OTHER)).status_code == 404
    r = client.post("/api/files/f_xl/to-sheet", headers=H(USER))
    assert r.status_code == 200, r.text
    assert r.json()["url"].endswith("S2/edit") and r.json()["title"] == "Outstanding"


def test_saved_report_keeps_sheet_link(client):
    r = client.post("/api/artifacts", json={"title": "Dec", "columns": ["a"], "rows": [[1]], "sql": "select 1"},
                    headers=H(USER))
    aid = r.json()["id"]
    assert client.patch(f"/api/artifacts/{aid}", json={"sheet_url": URL}, headers=H(USER)).status_code == 200
    saved = next(a for a in client.get("/api/exports", headers=H(USER)).json()["saved"] if a["id"] == aid)
    assert saved["sheet_url"] == URL
    bad = client.patch(f"/api/artifacts/{aid}", json={"sheet_url": "https://evil.example/x"}, headers=H(USER))
    assert bad.status_code == 400


# ---- the AI's tool ---------------------------------------------------------------------

CLAUDE = {"id": "claude-x", "label": "Claude X", "provider": "anthropic", "input_usd": 0.0, "output_usd": 0.0,
          "cache_read_usd": 0.0}


class Fake:
    def __init__(self, replies):
        self.replies, self.seen = list(replies), []

    async def complete(self, model, system, messages, specs, effort="medium", computer=None):
        self.seen.append([s.name for s in specs])
        return self.replies.pop(0)


def reply(text="", calls=()):
    return LLMResult(text=text, tool_calls=list(calls), usage=Usage(), stop="tool_use" if calls else "end",
                     served_model="claude-x")


def test_tool_creates_sheet_without_approval(client, google, monkeypatch):
    async def classify(text, conv_id, chosen=False):
        return {"intent": "data", "complex": False, "by": "rules"}

    fake = Fake([reply(calls=[ToolCall("s1", "mydrive_create_sheet", {
        "title": "Outstanding Dec", "tabs": [{"name": "Parties", "sql": SQL}]})]), reply("Sheet ban gayi.")])
    monkeypatch.setattr(router, "classify", classify)
    monkeypatch.setattr(router, "pick_model", lambda choice, route: (CLAUDE, "test"))
    monkeypatch.setattr(orchestrator, "get_provider", lambda name: fake)
    monkeypatch.setattr(store, "record_usage", lambda *a, **k: None)
    monkeypatch.setattr(google_login, "drive_connected", lambda email: True)
    conv, _ = store.ensure_conversation(None, "sheet", None, USER)

    async def go():
        return [ev async for ev in orchestrator.run(conv, "sheet bana do", user_email=USER)]

    ev = asyncio.run(go())
    assert "mydrive_create_sheet" in fake.seen[0]
    assert not any(e["type"] == "approval_required" for e in ev)
    res = next(e for e in ev if e["type"] == "tool_result")
    assert res["ok"] and res["result"]["url"] == URL and res["result"]["kind"] == "sheet"
    assert store.rows("SELECT conversation_id FROM sheets_made WHERE url=%s ORDER BY created_at DESC LIMIT 1",
                      (URL,))[0]["conversation_id"] == conv


def test_tool_hidden_without_google(monkeypatch):
    monkeypatch.setattr(google_login, "drive_connected", lambda email: False)
    assert "mydrive_create_sheet" not in [t.spec.name for t in tools.enabled_tools(None, "")]


def test_saved_report_csv_and_sheet(client, google):
    aid = client.post("/api/artifacts", json={"title": "Dec dues", "columns": ["Party", "Balance"],
                                              "rows": [["=ABC", 10.5]], "sql": ""}, headers=H(USER)).json()["id"]
    r = client.get(f"/api/artifacts/{aid}/csv", headers=H(USER))
    assert r.status_code == 200 and r.content.decode("utf-8-sig").splitlines()[1] == "'=ABC,10.5"
    r = client.post(f"/api/artifacts/{aid}/sheet", headers=H(USER))
    assert r.status_code == 200 and r.json()["url"] == URL
    saved = next(a for a in client.get("/api/exports", headers=H(USER)).json()["saved"] if a["id"] == aid)
    assert saved["sheet_url"] == URL
    assert client.get("/api/artifacts/nope/csv", headers=H(USER)).status_code == 404
