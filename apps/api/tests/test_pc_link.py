"""Desktop app pairing: the browser approves a one-time link, the app proves it started it (PKCE)."""

import base64
import hashlib

import pytest

from app import auth, office_pc, pc_link, store

pytestmark = pytest.mark.db

A = "ramesh@bhaskarsilkmills.in"
VERIFIER = "v" * 64


def challenge_for(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


CHALLENGE = challenge_for(VERIFIER)


def H(email):
    return {"authorization": "Bearer " + auth.make_token(email)[0]}


@pytest.fixture(autouse=True)
def clean(client):  # client: app start-up makes the tables
    before = {r["id"] for r in store.rows("SELECT id FROM pc_devices")}
    store.execute("DELETE FROM pc_links")
    yield
    store.execute("DELETE FROM pc_links")
    for r in store.rows("SELECT id FROM pc_devices"):
        if r["id"] not in before:
            office_pc.LINKS.pop(r["id"], None)
            store.execute("DELETE FROM pc_devices WHERE id=%s", (r["id"],))


def start(client, email=A, challenge=CHALLENGE, pc="OFFICE-PC1"):
    return client.post("/api/pc/link", json={"challenge": challenge, "pc": pc}, headers=H(email))


def exchange(client, code, verifier=VERIFIER):
    return client.post("/api/pc/link/exchange", json={"code": code, "verifier": verifier})


def test_link_needs_google_login(client):
    password = client.post("/api/login", json={"password": "test-password"}).json()["token"]
    r = client.post("/api/pc/link", json={"challenge": CHALLENGE, "pc": "X"},
                    headers={"authorization": "Bearer " + password})
    assert r.status_code == 400 and "Google" in r.json()["detail"]
    assert client.post("/api/pc/link", json={"challenge": CHALLENGE, "pc": "X"}).status_code == 401


def test_exchange_pairs_personal_pc_and_logs_in(client):
    code = start(client).json()["code"]
    r = exchange(client, code)
    assert r.status_code == 200, r.text
    out = r.json()
    assert auth.token_user(out["token"]) == A
    assert out["email"] == A
    assert out["device_key"].startswith("bsmpc_")
    assert office_pc.device_for_key(out["device_key"])["id"] == out["device_id"]
    assert office_pc.owner_of(out["device_id"]) == A
    assert out["name"] == "Ramesh's PC (OFFICE-PC1)"


def test_name_uses_first_word_of_google_name(client):
    store.execute("INSERT INTO users (email, name) VALUES (%s,%s) ON CONFLICT (email) DO UPDATE SET name=EXCLUDED.name",
                  ("suresh@bhaskarsilkmills.in", "Suresh Kumar"))
    try:
        code = start(client, email="suresh@bhaskarsilkmills.in", pc="ACCOUNTS").json()["code"]
        out = exchange(client, code).json()
        assert out["name"] == "Suresh's PC (ACCOUNTS)"
        assert out["user_name"] == "Suresh Kumar"  # the app signs the website in with the person's own name
    finally:
        store.execute("DELETE FROM users WHERE email=%s", ("suresh@bhaskarsilkmills.in",))


def test_wrong_verifier_refused_and_code_spent(client):
    code = start(client).json()["code"]
    r = exchange(client, code, verifier="w" * 64)
    assert r.status_code == 400 and "expired or is not valid" in r.json()["detail"]
    assert exchange(client, code).status_code == 400


def test_second_exchange_refused(client):
    code = start(client).json()["code"]
    assert exchange(client, code).status_code == 200
    assert exchange(client, code).status_code == 400


def test_link_older_than_five_minutes_refused(client, monkeypatch):
    code = start(client).json()["code"]
    real = pc_link.time.time
    monkeypatch.setattr(pc_link.time, "time", lambda: real() + 301)
    assert exchange(client, code).status_code == 400


def test_sixth_open_link_refused(client):
    for _ in range(5):
        assert start(client).status_code == 200
    r = start(client)
    assert r.status_code == 429 and "5 minute" in r.json()["detail"]


def test_bad_challenge_and_pc_refused(client):
    assert start(client, challenge="abc").status_code == 400
    assert start(client, pc="a\nb").status_code == 400
    assert start(client, pc="   ").status_code == 400
    assert start(client, pc="x" * 61).status_code == 400


def test_code_is_not_stored(client):
    code = start(client).json()["code"]
    for row in store.rows("SELECT * FROM pc_links"):
        assert code not in [str(v) for v in row.values()]


def test_exchange_and_version_work_without_login(client):
    r = client.get("/api/desktop/version")
    assert r.status_code == 200
    assert r.json()["version"] == pc_link.DESKTOP_VERSION and r.json()["url"].endswith("/BSM-AI-Setup.exe")
    assert exchange(client, "nahi-hai").status_code == 400  # refused by the link check, not by the login check
