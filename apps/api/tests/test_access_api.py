"""The Access page's API: admins add people and choose their modules (needs Postgres)."""

import uuid

import pytest
from test_api import fake_google, google_login_flow  # noqa: F401  (fixture)

from app import access, auth, main, store

pytestmark = pytest.mark.db
BOSS = "boss@bhaskarsilkmills.in"


def H(email):
    return {"authorization": "Bearer " + auth.make_token(email)[0]}


@pytest.fixture
def email(client, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", BOSS)
    e = f"n{uuid.uuid4().hex[:8]}@bhaskarsilkmills.in"
    yield e
    store.execute("DELETE FROM accounts WHERE email=%s", (e,))


def test_every_module_has_a_label():
    assert list(main.MODULE_LABELS) == list(access.MODULES)


def test_only_admins(client, email):
    for method, path, body in (("GET", "/api/access", None), ("POST", "/api/access", {"email": email, "name": "x"}),
                               ("PATCH", f"/api/access/{email}", {"active": False})):
        assert client.request(method, path, json=body, headers=H("ramesh@bhaskarsilkmills.in")).status_code == 403
        assert client.request(method, path, json=body).status_code == 401


def test_add_then_google_then_only_what_was_given(client, email, fake_google):  # noqa: F811
    fake_google["email"] = email
    assert "error" in google_login_flow(client)
    r = client.post("/api/access", json={"email": email.upper(), "name": "Naya", "modules": {"chat": "view", "skills": "view"}}, headers=H(BOSS))
    assert r.status_code == 200 and r.json()["email"] == email and r.json()["modules"] == {"chat": "view", "skills": "view"}
    me = {"authorization": "Bearer " + google_login_flow(client)["token"][0]}
    assert client.get("/api/skills", headers=me).status_code == 200
    assert client.get("/api/memory", headers=me).status_code == 403
    # a change counts from the next request, no new sign-in
    assert client.patch(f"/api/access/{email}", json={"modules": {"memory": "edit"}}, headers=H(BOSS)).status_code == 200
    assert client.get("/api/memory", headers=me).status_code == 200 and client.get("/api/skills", headers=me).status_code == 403
    assert client.patch(f"/api/access/{email}", json={"active": False}, headers=H(BOSS)).json()["active"] is False
    assert client.get("/api/memory", headers=me).status_code == 401


def test_list_and_errors(client, email):
    body = {"email": email, "name": "Naya", "modules": {}}
    assert client.post("/api/access", json=body, headers=H(BOSS)).status_code == 200
    assert client.post("/api/access", json=body, headers=H(BOSS)).status_code == 409
    assert client.patch(f"/api/access/{BOSS}", json={"active": False}, headers=H(BOSS)).status_code == 409
    assert client.patch("/api/access/no.one@x.in", json={"name": "x"}, headers=H(BOSS)).status_code == 404
    r = client.patch(f"/api/access/{email}", json={"modules": {"fms": "view"}}, headers=H(BOSS))
    assert r.status_code == 400 and "department" in r.json()["detail"]
    out = client.get("/api/access", headers=H(BOSS)).json()
    assert out["people"][0]["email"] == BOSS and out["people"][0]["admin"]
    row = next(p for p in out["people"] if p["email"] == email)
    assert row["updated_by"] == BOSS and row["modules"] == {}
    assert out["modules"][0] == {"key": "chat", "label": "Chat", "levels": ["view"]} and isinstance(out["departments"], list)
