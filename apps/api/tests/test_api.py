"""Login, private chats, run logs and crash handling, through the real API (needs Postgres)."""
import json
from urllib.parse import parse_qs, urlparse

import pytest

from app import auth, google_login, orchestrator, store

pytestmark = pytest.mark.db
EMAIL = "ravi@bhaskarsilkmills.in"


class Resp:
    def __init__(self, status, data=None, text=""):
        self.status_code, self._data, self.text = status, data, text or json.dumps(data)

    def json(self):
        return self._data


@pytest.fixture
def fake_google(monkeypatch):
    who = {"email": EMAIL, "refresh": "RT-secret"}

    def post(url, data=None, timeout=None, **_):
        if url == google_login.TOKEN_URL and data.get("grant_type") == "authorization_code":
            tok = {"access_token": "AT1", "expires_in": 3600, "scope": f"openid email profile {google_login.DRIVE_SCOPE}"}
            if who["refresh"]:  # Google sends a refresh token only on the consent screen
                tok["refresh_token"] = who["refresh"]
            return Resp(200, tok)
        if url == google_login.REVOKE_URL:
            return Resp(200, {})
        raise AssertionError(url)

    def get(url, params=None, headers=None, timeout=None, **_):
        if url == google_login.USERINFO_URL:
            return Resp(200, {"email": who["email"], "email_verified": True, "name": "Ravi Kumar"})
        raise AssertionError(url)

    monkeypatch.setattr(google_login.requests, "post", post)
    monkeypatch.setattr(google_login.requests, "get", get)
    yield who
    store.execute("DELETE FROM users WHERE email LIKE %s OR email LIKE %s", ("%@bhaskarsilkmills.in", "%@gmail.com"))


def google_login_flow(client, nxt="/"):
    r = client.get("/api/auth/google/start", params={"next": nxt}, follow_redirects=False)
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    r = client.get("/api/auth/google/callback", params={"code": "good", "state": state}, follow_redirects=False)
    return parse_qs(urlparse(r.headers["location"]).fragment)


def pw_headers(client):
    return {"authorization": "Bearer " + client.post("/api/login", json={"password": "test-password"}).json()["token"]}


def test_google_login_and_private_chats(client, fake_google):
    frag = google_login_flow(client, "/models")
    assert frag["email"] == [EMAIL] and frag["next"] == ["/models"]
    H = {"authorization": f"Bearer {frag['token'][0]}"}
    assert auth.token_user(frag["token"][0]) == EMAIL
    row = store.rows("SELECT refresh_token FROM users WHERE email=%s", (EMAIL,))[0]
    assert "RT-secret" not in row["refresh_token"]
    assert client.get("/api/me", headers=H).json()["drive"] is True

    conv, _ = store.ensure_conversation(None, "ravi private", None, EMAIL)
    P = pw_headers(client)
    assert conv in [c["id"] for c in client.get("/api/conversations", headers=H).json()]
    assert conv not in [c["id"] for c in client.get("/api/conversations", headers=P).json()]
    assert client.get(f"/api/conversations/{conv}", headers=P).status_code == 404
    store.execute("DELETE FROM messages WHERE conversation_id=%s", (conv,))
    store.execute("DELETE FROM conversations WHERE id=%s", (conv,))


def _secret_changes(monkeypatch):
    """What a server restart without APP_SECRET does: a new random secret, empty access cache."""
    monkeypatch.setattr(auth, "APP_SECRET", b"a-different-secret-after-restart")
    google_login._access.clear()


def test_unreadable_drive_token_is_dropped(client, fake_google, monkeypatch):
    google_login_flow(client)
    _secret_changes(monkeypatch)
    with pytest.raises(google_login.GoogleError, match="Sign in with Google again"):
        google_login.access_token(EMAIL)
    assert store.rows("SELECT refresh_token FROM users WHERE email=%s", (EMAIL,))[0]["refresh_token"] == ""
    assert not google_login.drive_connected(EMAIL)


def test_google_login_replaces_unreadable_drive_token(client, fake_google, monkeypatch):
    google_login_flow(client)
    _secret_changes(monkeypatch)
    fake_google["refresh"] = ""  # a normal sign-in: Google skips consent, so no new refresh token
    user = google_login.finish("good", "http://testserver")
    assert user["needs_consent"] is True  # the saved token can't be read, so ask for consent again
    fake_google["refresh"] = "RT-new"
    google_login.finish("good", "http://testserver")
    row = store.rows("SELECT refresh_token FROM users WHERE email=%s", (EMAIL,))[0]
    assert google_login._decrypt(row["refresh_token"]) == "RT-new"


def test_outside_email_refused(client, fake_google):
    fake_google["email"] = "someone@gmail.com"
    assert "not allowed" in google_login_flow(client).get("error", [""])[0]


def test_tampered_state_refused(client, fake_google):
    r = client.get("/api/auth/google/start", follow_redirects=False)
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    r = client.get("/api/auth/google/callback", params={"code": "x", "state": state[:-2] + "00"}, follow_redirects=False)
    assert "error=" in r.headers["location"]


def test_run_logs_are_admin_only(client, fake_google):
    H = {"authorization": f"Bearer {google_login_flow(client)['token'][0]}"}
    assert client.get("/api/runs", headers=H).status_code == 403  # Google user, ADMIN_EMAILS empty
    r = client.get("/api/runs", headers=pw_headers(client))
    assert r.status_code == 200 and "summary" in r.json()


def test_crash_becomes_a_message_and_a_log_row(client, monkeypatch):
    async def boom(*a, **k):
        yield {"type": "route", "model_label": "Test model", "intent": "data", "complex": False, "router": "rule", "reason": ""}
        raise RuntimeError("kaboom")

    monkeypatch.setattr(orchestrator, "run", boom)
    P = pw_headers(client)
    body = client.post("/api/chat", json={"message": "crash test"}, headers=P).text
    events = [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")]
    err = [e for e in events if e["type"] == "error"]
    assert err and "ref:" in err[0]["message"]
    ref = err[0]["message"].split("ref: ")[1].rstrip(")")
    run = client.get(f"/api/runs/{ref}", headers=P).json()
    assert run["status"] == "crash" and "kaboom" in run["error"] and run["models"] == ["Test model"]
    store.execute("DELETE FROM runs WHERE id=%s", (ref,))
    store.execute("DELETE FROM messages WHERE conversation_id=%s", (run["conversation_id"],))
    store.execute("DELETE FROM conversations WHERE id=%s", (run["conversation_id"],))


def test_chat_run_is_logged_with_flags(client, monkeypatch):
    async def fake(*a, **k):
        yield {"type": "route", "model_label": "Test model", "intent": "data", "complex": False, "router": "rule", "reason": ""}
        yield {"type": "tool_call", "id": "c1", "name": "mydrive_sheet_total", "input": {"file_id": "x"}}
        yield {"type": "tool_result", "id": "c1", "ok": True, "result": {"grand_total": {"Amount": 1037000}}, "ms": 5}
        yield {"type": "answer", "text": "Total ₹12,40,000 hai."}
        yield {"type": "done", "steps": 2, "rows_read": 0, "seconds": 1.0, "cost_inr": 0.01, "models": ["Test model"]}

    monkeypatch.setattr(orchestrator, "run", fake)
    P = pw_headers(client)
    client.post("/api/chat", json={"message": "flag test"}, headers=P)
    runs = client.get("/api/runs", headers=P, params={"flagged": 1}).json()["runs"]
    mine = next(r for r in runs if r["question"] == "flag test")
    assert mine["status"] == "ok" and mine["flags"][0] == "numbers_not_in_data: ₹12,40,000"
    conv = client.get(f"/api/runs/{mine['id']}", headers=P).json()["conversation_id"]
    store.execute("DELETE FROM runs WHERE id=%s", (mine["id"],))
    store.execute("DELETE FROM messages WHERE conversation_id=%s", (conv,))
    store.execute("DELETE FROM conversations WHERE id=%s", (conv,))


def test_active_login_is_renewed(client):
    import time
    fresh = client.post("/api/login", json={"password": "test-password"}).json()["token"]
    r = client.get("/api/me", headers={"authorization": f"Bearer {fresh}"})
    assert r.status_code == 200 and auth.TOKEN_HEADER not in r.headers  # just issued: nothing to renew

    exp = int(time.time() + auth.TOKEN_DAYS * 86400 - 2 * 3600)  # issued two hours ago
    old = f"{exp}.{auth.sign(str(exp))}"
    r = client.get("/api/me", headers={"authorization": f"Bearer {old}"})
    new = r.headers[auth.TOKEN_HEADER]
    assert auth.token_user(new) == "" and int(new.split(".")[0]) > exp

    expired = f"{int(time.time()) - 5}.{auth.sign(str(int(time.time()) - 5))}"
    r = client.get("/api/me", headers={"authorization": f"Bearer {expired}"})
    assert r.status_code == 401 and auth.TOKEN_HEADER not in r.headers


def test_google_login_is_renewed_with_same_email():
    import time
    exp = int(time.time() + auth.TOKEN_DAYS * 86400 - 2 * 3600)
    payload = f"{exp}.{auth._b64(EMAIL)}"
    assert auth.token_user(auth.renewed_token(f"{payload}.{auth.sign(payload)}")) == EMAIL


def test_auth_config_says_if_logins_survive_restart(client):
    c = client.get("/api/auth/config").json()
    assert c["login_days"] == 7 and c["login_survives_restart"] is True


def _chat_with_file(client, monkeypatch, headers, file_id="file_t1"):
    async def fake(*a, **k):
        yield {"type": "llm", "step": 1, "model": "Claude", "thinking": "", "text": "", "input_tokens": 1,
               "cached_tokens": 0, "output_tokens": 1, "cost_inr": 0.0, "notes": []}
        yield {"type": "file", "step": 1, "file_id": file_id, "name": "Outstanding Dec.xlsx", "mime": "application/x"}
        yield {"type": "answer", "text": "Excel bana di."}
        yield {"type": "done", "steps": 1, "rows_read": 0, "seconds": 1.0, "cost_inr": 0.0, "models": ["Claude"]}

    class FakeClaude:
        async def download(self, fid):
            return b"xlsx-bytes-" + fid.encode(), "Outstanding Dec.xlsx", "application/x"

    from app import main
    monkeypatch.setattr(orchestrator, "run", fake)
    monkeypatch.setattr(main, "get_provider", lambda name: FakeClaude())
    monkeypatch.setattr(main, "has_key", lambda provider: True)
    out = client.post("/api/chat", json={"message": "excel bana do"}, headers=headers).text
    return json.loads(out.split("data: ")[1])["conversation_id"]


def _forget(conv):
    store.execute("DELETE FROM files WHERE conversation_id=%s", (conv,))
    store.execute("DELETE FROM runs WHERE conversation_id=%s", (conv,))
    store.execute("DELETE FROM messages WHERE conversation_id=%s", (conv,))
    store.execute("DELETE FROM conversations WHERE id=%s", (conv,))


def test_file_event_saved_and_downloadable(client, monkeypatch):
    P = pw_headers(client)
    conv = _chat_with_file(client, monkeypatch, P)
    r = client.get("/api/files/file_t1", headers=P)
    assert r.status_code == 200 and r.content == b"xlsx-bytes-file_t1"
    assert r.headers["content-type"].startswith("application/x")
    assert "attachment" in r.headers["content-disposition"] and "Outstanding%20Dec.xlsx" in r.headers["content-disposition"]
    # the saved chat replays the file step, so the button comes back after a reload
    steps = client.get(f"/api/conversations/{conv}", headers=P).json()["messages"][-1]["meta"]["steps"]
    assert any(s["type"] == "file" and s["file_id"] == "file_t1" for s in steps)
    _forget(conv)


def test_file_download_other_user_blocked(client, monkeypatch, fake_google):
    P = pw_headers(client)
    conv = _chat_with_file(client, monkeypatch, P, "file_t2")
    other = {"authorization": f"Bearer {google_login_flow(client)['token'][0]}"}
    assert client.get("/api/files/file_t2", headers=other).status_code == 404
    _forget(conv)


def test_unknown_file_404(client):
    assert client.get("/api/files/file_nope", headers=pw_headers(client)).status_code == 404


def test_download_without_claude_key_says_so(client, monkeypatch):
    from app import main
    P = pw_headers(client)
    conv = _chat_with_file(client, monkeypatch, P, "file_t3")
    monkeypatch.setattr(main, "has_key", lambda provider: False)
    r = client.get("/api/files/file_t3", headers=P)
    assert r.status_code == 503 and "ANTHROPIC_API_KEY" in r.json()["detail"]
    _forget(conv)


def test_download_that_hangs_gives_up(client, monkeypatch):
    from app import main
    P = pw_headers(client)
    conv = _chat_with_file(client, monkeypatch, P, "file_t4")

    class Slow:
        async def download(self, fid):
            import asyncio
            await asyncio.sleep(30)

    monkeypatch.setattr(main, "get_provider", lambda name: Slow())
    monkeypatch.setattr(main, "FILE_DOWNLOAD_TIMEOUT", 0.2)
    r = client.get("/api/files/file_t4", headers=P)
    assert r.status_code == 504
    _forget(conv)


# ---- sheet changes page ------------------------------------------------------

def _sheet_change(monkeypatch, who):
    """One applied sample sheet edit by `who`; returns (fake sheet, plan id)."""
    import asyncio

    from app import sheet_edit
    from tests.sheet_fakes import FakeSheetIO

    io = FakeSheetIO()
    monkeypatch.setattr(sheet_edit, "IO", io)
    real = google_login.drive_connected
    monkeypatch.setattr(google_login, "drive_connected", lambda e: True)
    sheet_edit.RUN.set({"run_id": "t", "previews": 0})
    plan = asyncio.run(sheet_edit.preview({"spreadsheet": "Sample Scoring", "changes": [
        {"rows": {"match": {"Name": "Asha"}}, "set": {"Score": "82"}}]}, io, who))
    asyncio.run(sheet_edit.apply({"plan_id": plan["plan_id"]}, io, who))
    monkeypatch.setattr(google_login, "drive_connected", real)
    return io, plan["plan_id"]


def _forget_sheet(*who):
    for w in who:
        store.execute("DELETE FROM sheet_plans WHERE user_email=%s", (w,))
        store.execute("DELETE FROM sheet_changes WHERE user_email=%s", (w,))


def test_sheet_changes_lists_own_only(client, fake_google, monkeypatch):
    frag = google_login_flow(client)
    H = {"authorization": f"Bearer {frag['token'][0]}"}
    _sheet_change(monkeypatch, EMAIL)
    _sheet_change(monkeypatch, "someone@bhaskarsilkmills.in")
    rows = client.get("/api/sheet-changes", headers=H).json()
    assert rows and {r["user_email"] for r in rows} == {EMAIL}
    assert rows[0]["cell"] == "'Sheet1'!B2" and rows[0]["after"] == "82" and rows[0]["spreadsheet_name"] == "Sample Scoring"
    _forget_sheet(EMAIL, "someone@bhaskarsilkmills.in")


def test_admin_sees_all_changes(client, fake_google, monkeypatch):
    frag = google_login_flow(client)
    H = {"authorization": f"Bearer {frag['token'][0]}"}
    _sheet_change(monkeypatch, "someone@bhaskarsilkmills.in")
    monkeypatch.setattr(auth, "is_admin", lambda user: user == EMAIL)
    rows = client.get("/api/sheet-changes", headers=H).json()
    assert "someone@bhaskarsilkmills.in" in {r["user_email"] for r in rows}
    _forget_sheet("someone@bhaskarsilkmills.in")


def test_undo_endpoint_requires_connected_drive(client, monkeypatch):
    P = pw_headers(client)
    _, plan_id = _sheet_change(monkeypatch, "")
    r = client.post(f"/api/sheet-changes/{plan_id}/undo", headers=P)
    assert r.status_code == 403 and "Sign in with Google" in r.json()["detail"]
    _forget_sheet("")


def test_undo_endpoint_restores(client, fake_google, monkeypatch):
    frag = google_login_flow(client)
    H = {"authorization": f"Bearer {frag['token'][0]}"}
    io, plan_id = _sheet_change(monkeypatch, EMAIL)
    assert io.cell("Sheet1!B2") == "82"
    r = client.post(f"/api/sheet-changes/{plan_id}/undo", headers=H)
    assert r.status_code == 200 and r.json()["status"] == "applied" and io.cell("Sheet1!B2") == "75"
    _forget_sheet(EMAIL)


def test_undo_someone_elses_plan_404(client, fake_google, monkeypatch):
    frag = google_login_flow(client)
    H = {"authorization": f"Bearer {frag['token'][0]}"}
    _, plan_id = _sheet_change(monkeypatch, "someone@bhaskarsilkmills.in")
    assert client.post(f"/api/sheet-changes/{plan_id}/undo", headers=H).status_code == 404
    _forget_sheet("someone@bhaskarsilkmills.in")
