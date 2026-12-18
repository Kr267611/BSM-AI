"""Pairing: browser link + loopback + PKCE, then the code is traded for a device key and a login."""

import base64
import hashlib
import json
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

import pairing


def get(url: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, ""


def later(fn, delay=0.2):
    t = threading.Thread(target=lambda: (time.sleep(delay), fn()), daemon=True)
    t.start()
    return t


def test_pkce_challenge_matches_verifier():
    verifier, challenge = pairing.make_pkce()
    assert len(verifier) >= 43 and len(challenge) == 43
    assert challenge == base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    assert pairing.make_pkce()[0] != verifier


def test_link_url_encodes_pc_name(monkeypatch):
    monkeypatch.setattr(pairing, "WEB_URL", "https://web.example")
    url = pairing.link_url(50123, "c" * 43, "Accounts PC 2")
    parts = urlsplit(url)
    assert url.startswith("https://web.example/link?")
    assert parse_qs(parts.query) == {"port": ["50123"], "challenge": ["c" * 43], "pc": ["Accounts PC 2"]}


def test_loopback_returns_code():
    lb = pairing.Loopback()
    port = lb.start()
    replies = []
    later(lambda: replies.append(get(f"http://127.0.0.1:{port}/done?code=abc123")))
    assert lb.wait(5) == "abc123"
    time.sleep(0.3)
    assert replies and replies[0][0] == 200 and "Go back" in replies[0][1]


def test_loopback_ignores_other_paths():
    lb = pairing.Loopback()
    port = lb.start()
    seen = []
    later(lambda: (seen.append(get(f"http://127.0.0.1:{port}/favicon.ico")),
                   seen.append(get(f"http://127.0.0.1:{port}/done?code=xyz"))))
    assert lb.wait(5) == "xyz"
    time.sleep(0.3)
    assert seen[0][0] == 404


def test_loopback_cancel_and_timeout_give_none():
    lb = pairing.Loopback()
    port = lb.start()
    later(lambda: get(f"http://127.0.0.1:{port}/done?cancel=1"))
    assert lb.wait(5) is None
    lb2 = pairing.Loopback()
    lb2.start()
    t = time.monotonic()
    assert lb2.wait(0.5) is None and time.monotonic() - t < 3


def test_loopback_binds_localhost_only():
    lb = pairing.Loopback()
    lb.start()
    assert lb.address()[0] == "127.0.0.1"
    lb.wait(0.1)


class FakeApi(BaseHTTPRequestHandler):
    status = 200
    body: dict = {}
    seen: list = []

    def do_POST(self):
        n = int(self.headers.get("content-length", 0))
        FakeApi.seen.append((self.path, json.loads(self.rfile.read(n))))
        data = json.dumps(FakeApi.body).encode()
        self.send_response(FakeApi.status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


@pytest.fixture
def api(monkeypatch):
    srv = HTTPServer(("127.0.0.1", 0), FakeApi)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(pairing, "API_URL", f"http://127.0.0.1:{srv.server_address[1]}")
    FakeApi.seen = []
    yield FakeApi
    srv.shutdown()


def test_exchange_ok_and_error(api):
    api.status, api.body = 200, {"device_key": "bsmpc_x", "token": "t", "email": "ramesh@bhaskarsilkmills.in"}
    assert pairing.exchange("code1", "ver1")["device_key"] == "bsmpc_x"
    assert api.seen[-1] == ("/api/pc/link/exchange", {"code": "code1", "verifier": "ver1"})
    api.status, api.body = 400, {"detail": "This link has expired or is not valid. In the BSM AI app, click 'Connect this PC' again."}
    with pytest.raises(pairing.PairingError, match="expired"):
        pairing.exchange("code1", "ver1")


def test_exchange_server_unreachable(monkeypatch):
    monkeypatch.setattr(pairing, "API_URL", "http://127.0.0.1:9")
    with pytest.raises(pairing.PairingError, match="Could not reach BSM AI"):
        pairing.exchange("c", "v")


def test_pair_opens_browser_and_exchanges(monkeypatch):
    got = {}

    def fake_exchange(code, verifier):
        got["code"], got["verifier"] = code, verifier
        return {"device_key": "bsmpc_x"}

    def browser(url):
        q = parse_qs(urlsplit(url).query)
        got["challenge"], got["pc"] = q["challenge"][0], q["pc"][0]
        later(lambda: get(f"http://127.0.0.1:{q['port'][0]}/done?code=thecode"))
        return True

    monkeypatch.setattr(pairing, "exchange", fake_exchange)
    assert pairing.pair("OFFICE-PC1", open_browser=browser, timeout=5) == {"device_key": "bsmpc_x"}
    assert got["code"] == "thecode" and got["pc"] == "OFFICE-PC1"
    assert got["challenge"] == base64.urlsafe_b64encode(hashlib.sha256(got["verifier"].encode()).digest()).decode().rstrip("=")


def test_pair_cancelled_returns_none(monkeypatch):
    def browser(url):
        port = parse_qs(urlsplit(url).query)["port"][0]
        later(lambda: get(f"http://127.0.0.1:{port}/done?cancel=1"))

    monkeypatch.setattr(pairing, "exchange", lambda c, v: pytest.fail("no exchange on cancel"))
    assert pairing.pair("PC", open_browser=browser, timeout=5) is None
