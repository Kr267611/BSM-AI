"""Login: a shared password, or "Sign in with Google" (google_login.py).

Login is on when APP_PASSWORD or Google sign-in is set. A login returns a
signed token; every other /api route needs it as `Authorization: Bearer`.

Token formats (both stay valid):
  <exp>.<sig>                 shared password, no personal identity
  <exp>.<email_b64>.<sig>     a person who signed in with Google

Without either login (local development) all routes are open.
"""

import base64
import hashlib
import hmac
import os
import re
import secrets
import time

from . import config  # noqa: F401  (loads .env before the values below are read)

APP_PASSWORD = os.getenv("APP_PASSWORD", "")
# A missing secret means tokens stop working after a restart; set APP_SECRET in production.
SECRET_SET = bool(os.getenv("APP_SECRET", "").strip())
APP_SECRET = (os.getenv("APP_SECRET", "").strip() or secrets.token_hex(32)).encode()
if not SECRET_SET:
    print("WARNING: APP_SECRET is not set, so every server restart logs everyone out.", flush=True)
# A login lasts this many days after the last use: each request with a token older than RENEW_AFTER
# gets a fresh one back (header X-BSM-Token), so only TOKEN_DAYS without opening the app logs you out.
TOKEN_DAYS = float(os.getenv("APP_TOKEN_DAYS", "7"))
RENEW_AFTER = 3600
TOKEN_HEADER = "X-BSM-Token"

OPEN_PATHS = {"/api/health", "/api/login", "/api/auth/config", "/api/auth/google/start", "/api/auth/google/callback",
              "/api/pc/link/exchange", "/api/desktop/version"}


def google_enabled() -> bool:
    return bool(os.getenv("GOOGLE_CLIENT_ID", "").strip() and os.getenv("GOOGLE_CLIENT_SECRET", "").strip())


def enabled() -> bool:
    return bool(APP_PASSWORD) or google_enabled()


def admin_emails() -> set[str]:
    return {e.strip().lower() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()}


def is_admin(user: str) -> bool:
    """Who may see everyone's run logs and run evals.
    ADMIN_EMAILS set: only those Google accounts. Not set: the shared password login (the owner's backup)."""
    admins = admin_emails()
    return user.lower() in admins if admins else user == ""


# Department score tables, plus ways to name a table the text can't show: u&"..." escapes, and functions
# that run a query or read a whole schema from a string (query_to_xml, schema_to_xml, ts_stat, ...),
# and set_config, which can switch the reader role off.
DEPT_SQL = re.compile(r"(?i)dept_\w+|u&\s*[\"']|\w*_to_xml\w*|ts_stat|dblink\w*|set_config")
DEPT_REFUSED = "Department score sirf admin dekh sakte hain."


def dept_sql_blocked(sql: str, user: str) -> bool:
    """Department scores (warehouse.dept_*) are for admins only: True when this SQL touches them for a non-admin."""
    return bool(DEPT_SQL.search(str(sql or ""))) and not is_admin(user)


def sign(payload: str) -> str:
    return hmac.new(APP_SECRET, payload.encode(), hashlib.sha256).hexdigest()


def check_password(password: str) -> bool:
    return bool(APP_PASSWORD) and hmac.compare_digest(password.encode(), APP_PASSWORD.encode())


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def _unb64(text: str) -> str:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)).decode()


def make_token(email: str = "") -> tuple[str, int]:
    exp = int(time.time() + TOKEN_DAYS * 86400)
    if not email:
        return f"{exp}.{sign(str(exp))}", exp
    payload = f"{exp}.{_b64(email.lower())}"
    return f"{payload}.{sign(payload)}", exp


def token_user(token: str) -> str | None:
    """None = invalid or expired; "" = valid password login; otherwise the signed-in email."""
    parts = token.split(".")
    if len(parts) == 2:
        exp, sig = parts
        payload, email = exp, ""
    elif len(parts) == 3:
        exp, enc, sig = parts
        payload = f"{exp}.{enc}"
        try:
            email = _unb64(enc)
        except (ValueError, UnicodeDecodeError):
            return None
    else:
        return None
    if not exp.isdigit() or not sig or not hmac.compare_digest(sig, sign(payload)):
        return None
    if int(exp) <= time.time():
        return None
    return email


def renewed_token(token: str) -> str | None:
    """A fresh token for a valid one issued more than RENEW_AFTER seconds ago, else None."""
    user = token_user(token) if token else None
    if user is None:
        return None
    exp = int(token.split(".", 1)[0])
    if exp - time.time() > TOKEN_DAYS * 86400 - RENEW_AFTER:
        return None
    return make_token(user)[0]


def bearer(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        return ""
    return authorization[7:].strip()


def request_user(path: str, method: str, authorization: str | None) -> str | None:
    """The caller's email ("" when no personal login is needed or used); None = not allowed."""
    token = bearer(authorization)
    user = token_user(token) if token else None
    if not enabled() or method == "OPTIONS" or not path.startswith("/api/") or path in OPEN_PATHS:
        return user or ""
    return user
