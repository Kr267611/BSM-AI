"""Simple shared-password login.

Set APP_PASSWORD to turn it on. The login endpoint returns a signed token
(expiry + HMAC); every other /api route needs it as `Authorization: Bearer`.
Without APP_PASSWORD (local development) all routes are open.
"""

import hashlib
import hmac
import os
import secrets
import time

from . import config  # noqa: F401  (loads .env before the values below are read)

APP_PASSWORD = os.getenv("APP_PASSWORD", "")
# A missing secret means tokens stop working after a restart; set APP_SECRET in production.
APP_SECRET = (os.getenv("APP_SECRET") or secrets.token_hex(32)).encode()
TOKEN_DAYS = float(os.getenv("APP_TOKEN_DAYS", "7"))

OPEN_PATHS = {"/api/health", "/api/login"}


def enabled() -> bool:
    return bool(APP_PASSWORD)


def _sign(payload: str) -> str:
    return hmac.new(APP_SECRET, payload.encode(), hashlib.sha256).hexdigest()


def check_password(password: str) -> bool:
    return enabled() and hmac.compare_digest(password.encode(), APP_PASSWORD.encode())


def make_token() -> tuple[str, int]:
    exp = int(time.time() + TOKEN_DAYS * 86400)
    return f"{exp}.{_sign(str(exp))}", exp


def valid_token(token: str) -> bool:
    exp, _, sig = token.partition(".")
    if not exp.isdigit() or not sig:
        return False
    if not hmac.compare_digest(sig, _sign(exp)):
        return False
    return int(exp) > time.time()


def request_allowed(path: str, method: str, authorization: str | None) -> bool:
    if not enabled() or method == "OPTIONS" or not path.startswith("/api/") or path in OPEN_PATHS:
        return True
    if not authorization or not authorization.lower().startswith("bearer "):
        return False
    return valid_token(authorization[7:].strip())
