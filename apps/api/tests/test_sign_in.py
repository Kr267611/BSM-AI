"""Who can sign in, how, and when a login ends (needs Postgres)."""

import uuid

import pytest
from test_api import fake_google, google_login_flow  # noqa: F401  (fixture)

from app import access, auth, google_login, pc_link, store

pytestmark = pytest.mark.db
BOSS = "boss@bhaskarsilkmills.in"


def bearer(token):
    return {"authorization": f"Bearer {token}"}


@pytest.fixture
def admins(client, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", BOSS)


@pytest.fixture
def someone(client, admins):
    email = f"s{uuid.uuid4().hex[:8]}@bhaskarsilkmills.in"
    access.create(email, "Suresh Kumar", {"chat": "view", "computer": "view"}, [], BOSS)
    yield email
    store.execute("DELETE FROM accounts WHERE email=%s", (email,))


def test_disabled_person_gets_401_on_next_request(client, someone):
    H = bearer(auth.make_token(someone)[0])
    assert client.get("/api/conversations", headers=H).status_code == 200
    access.update(someone, active=False, by=BOSS)
    assert client.get("/api/conversations", headers=H).status_code == 401
    access.update(someone, active=True, by=BOSS)
    assert client.get("/api/conversations", headers=H).status_code == 200


def test_me_says_what_this_person_may_do(client, someone):
    me = client.get("/api/me", headers=bearer(auth.make_token(someone)[0])).json()
    assert me["modules"] == {"chat": "view", "computer": "view"} and me["departments"] == []
    assert me["email"] == someone and me["name"] == "Suresh Kumar" and me["admin"] is False


def test_google_needs_to_be_listed(client, admins, fake_google):  # noqa: F811
    fake_google["email"] = "not.listed@bhaskarsilkmills.in"
    frag = google_login_flow(client)
    assert "token" not in frag and "has not been added" in frag["error"][0]
    assert not google_login.get_user("not.listed@bhaskarsilkmills.in")


def test_listed_person_outside_domain_can_use_google(client, admins, fake_google):  # noqa: F811
    email = f"out{uuid.uuid4().hex[:6]}@gmail.com"
    access.create(email, "Out Side", {"chat": "view"}, [], BOSS)
    try:
        fake_google["email"] = email
        token = google_login_flow(client)["token"][0]
        assert client.get("/api/conversations", headers=bearer(token)).status_code == 200
        access.update(email, active=False, by=BOSS)
        assert "has not been added" in google_login_flow(client)["error"][0]
    finally:
        store.execute("DELETE FROM accounts WHERE email=%s", (email,))


def test_admin_not_in_list_can_use_google(client, admins, fake_google):  # noqa: F811
    fake_google["email"] = BOSS
    store.execute("DELETE FROM accounts WHERE email=%s", (BOSS,))
    token = google_login_flow(client)["token"][0]
    assert client.get("/api/me", headers=bearer(token)).json()["admin"] is True


def test_shared_password_only_without_admins(client, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", "")
    r = client.post("/api/login", json={"password": "test-password"})
    H = bearer(r.json()["token"])
    assert client.get("/api/me", headers=H).json()["admin"] is True
    assert client.get("/api/auth/config").json()["password"] is True
    monkeypatch.setenv("ADMIN_EMAILS", BOSS)
    assert client.get("/api/me", headers=H).status_code == 401
    assert client.post("/api/login", json={"password": "test-password"}).status_code == 401
    assert client.get("/api/auth/config").json()["password"] is False


def test_pc_pairing_refused_if_access_went_meanwhile(client, someone):
    verifier = "v" * 64
    code = pc_link.start(someone, pc_link._b64_sha256(verifier), "OFFICE-PC1")
    access.update(someone, modules={"chat": "view"}, by=BOSS)
    r = client.post("/api/pc/link/exchange", json={"code": code, "verifier": verifier})
    assert r.status_code == 403
    access.update(someone, modules={"chat": "view", "computer": "view"}, by=BOSS)
    code = pc_link.start(someone, pc_link._b64_sha256(verifier), "OFFICE-PC1")
    out = client.post("/api/pc/link/exchange", json={"code": code, "verifier": verifier}).json()
    assert out["user_name"] == "Suresh Kumar" and out["name"] == "Suresh's PC (OFFICE-PC1)"
