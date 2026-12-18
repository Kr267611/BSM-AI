"""Pair this PC with the signed-in person, without anyone copying a key.

The pattern apps use for sign-in (OAuth for native apps): open the website's /link page in the normal browser,
where the person is already signed in; the page sends a one-time code back to a tiny server on 127.0.0.1;
the app trades that code, plus a secret only it knows (PKCE verifier), for a device key and a login.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import threading
import urllib.error
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

WEB_URL = os.environ.get("BSM_WEB_URL", "https://bsm-ai-rho.vercel.app").rstrip("/")
API_URL = os.environ.get("BSM_API_URL", "https://bsm-ai.onrender.com").rstrip("/")
UNREACHABLE = "Could not reach BSM AI. Check the internet connection and try again."

PAGE = """<!doctype html><meta charset="utf-8"><title>BSM AI</title>
<body style="font-family:Segoe UI,sans-serif;background:#111;color:#eee;display:grid;place-items:center;height:90vh">
<p style="font-size:18px">{text}</p></body>"""
DONE_TEXT = "Done. Go back to the BSM AI app; you can close this tab."
CANCEL_TEXT = "Connecting was cancelled. You can close this tab."


class PairingError(Exception):
    """Pairing failed; the message is for the person."""


def make_pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


def link_url(port: int, challenge: str, pc: str) -> str:
    return f"{WEB_URL}/link?" + urlencode({"port": port, "challenge": challenge, "pc": pc})


class Loopback:
    """A one-shot web server on 127.0.0.1 that waits for the /link page to send the code back."""

    def __init__(self):
        self._done = threading.Event()
        self._code: str | None = None
        self._server: HTTPServer | None = None

    def start(self) -> int:
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                parts = urlsplit(self.path)
                if parts.path != "/done" or owner._done.is_set():
                    self.send_error(404)
                    return
                q = parse_qs(parts.query)
                code = (q.get("code") or [""])[0]
                body = PAGE.format(text=DONE_TEXT if code else CANCEL_TEXT).encode("utf-8")
                self.send_response(200)
                self.send_header("content-type", "text/html; charset=utf-8")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                owner._code = code or None
                owner._done.set()

            def log_message(self, *args):
                pass

        self._server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True).start()
        return self._server.server_address[1]

    def address(self) -> tuple[str, int]:
        assert self._server
        return self._server.server_address[:2]

    def wait(self, timeout: float) -> str | None:
        self._done.wait(timeout)
        if self._server:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        return self._code if self._done.is_set() else None


def exchange(code: str, verifier: str) -> dict:
    req = urllib.request.Request(f"{API_URL}/api/pc/link/exchange", method="POST",
                                 data=json.dumps({"code": code, "verifier": verifier}).encode(),
                                 headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read()).get("detail")
        except (ValueError, AttributeError, OSError):
            detail = None
        raise PairingError(detail if isinstance(detail, str) else f"BSM AI refused the request ({e.code}).")
    except (urllib.error.URLError, OSError, ValueError):
        raise PairingError(UNREACHABLE)


def pair(pc: str, open_browser=webbrowser.open, timeout: float = 600) -> dict | None:
    """Open the /link page and wait. Returns the device key and login, or None if the person cancelled."""
    verifier, challenge = make_pkce()
    lb = Loopback()
    port = lb.start()
    open_browser(link_url(port, challenge, pc))
    code = lb.wait(timeout)
    if not code:
        return None
    return exchange(code, verifier)
