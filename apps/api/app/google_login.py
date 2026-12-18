"""Sign in with Google, and each person's own Drive access for the agent.

Flow (all on the API's domain, so the state cookie stays first-party):
  /api/auth/google/start     -> Google consent (company domain only, Drive read-only)
  /api/auth/google/callback  -> checks state + cookie, swaps the code for tokens,
                                reads the email, stores the refresh token encrypted,
                                then sends the browser back to the web app with a
                                signed login token in the URL fragment.

The refresh token is stored encrypted with a key derived from APP_SECRET, so
APP_SECRET must be set (and kept) in production. Drive access is read-only:
the agent can search and read what the person can already see, never change it.

Settings:
  GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET   OAuth client (type "Web application")
  ALLOWED_EMAIL_DOMAIN                     e.g. bhaskarsilkmills.in (comma list allowed)
  ALLOWED_EMAILS                           extra single addresses that may sign in
  PUBLIC_WEB_URL                           where the web app lives (to send people back)
  PUBLIC_API_URL                           this API's public address (for the redirect URI)
"""

import base64
import hashlib
import json
import os
import re
import secrets
import threading
import time
from contextvars import ContextVar
from urllib.parse import urlencode

import requests
from cryptography.fernet import Fernet, InvalidToken

from . import auth, store

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.readonly"
FILE_SCOPE = "https://www.googleapis.com/auth/drive.file"  # create new sheets; touches only files the app made
EDIT_SCOPE = "https://www.googleapis.com/auth/drive"  # rename / move / Trash / edit the person's own files
SCOPES = f"openid email profile {DRIVE_SCOPE} {FILE_SCOPE} {EDIT_SCOPE}"
STATE_MAX_AGE = 15 * 60
STATE_COOKIE = "bsm_oauth"
TIMEOUT = 20

# The person the agent is working for right now (set per chat run; tools read it).
CURRENT_USER: ContextVar[str] = ContextVar("bsm_current_user", default="")

_access: dict[str, tuple[str, float]] = {}  # email -> (access token, expires at)
_lock = threading.Lock()


class GoogleError(Exception):
    """A message safe to show to the person signing in."""


# ---- settings ---------------------------------------------------------------

def client_id() -> str:
    return os.getenv("GOOGLE_CLIENT_ID", "").strip()


def client_secret() -> str:
    return os.getenv("GOOGLE_CLIENT_SECRET", "").strip()


def allowed_domains() -> list[str]:
    return [d.strip().lower().lstrip("@") for d in os.getenv("ALLOWED_EMAIL_DOMAIN", "").split(",") if d.strip()]


def allowed_emails() -> set[str]:
    return {e.strip().lower() for e in os.getenv("ALLOWED_EMAILS", "").split(",") if e.strip()}


def web_url() -> str:
    return (os.getenv("PUBLIC_WEB_URL", "").strip() or "http://localhost:3000").rstrip("/")


def redirect_uri(request_base: str) -> str:
    base = os.getenv("PUBLIC_API_URL", "").strip() or request_base
    return base.rstrip("/") + "/api/auth/google/callback"


def email_allowed(email: str) -> bool:
    email = email.lower()
    if email in allowed_emails():
        return True
    return email.rpartition("@")[2] in allowed_domains()


# ---- encryption of stored refresh tokens ----------------------------------

def _fernet() -> Fernet:
    key = base64.urlsafe_b64encode(hashlib.sha256(b"bsm-google-tokens:" + auth.APP_SECRET).digest())
    return Fernet(key)


def _encrypt(text: str) -> str:
    return _fernet().encrypt(text.encode()).decode()


def _decrypt(text: str) -> str:
    return _fernet().decrypt(text.encode()).decode()


def _readable(text: str) -> bool:
    """False for a token saved under another APP_SECRET (e.g. before it was set): it can never be used."""
    try:
        _decrypt(text)
        return True
    except InvalidToken:
        return False


# ---- state (CSRF) -------------------------------------------------------------

def make_state(next_path: str, consent: bool) -> tuple[str, str]:
    """Returns (state for Google, nonce for the cookie)."""
    nonce = secrets.token_urlsafe(16)
    body = base64.urlsafe_b64encode(json.dumps(
        {"n": nonce, "t": int(time.time()), "next": safe_next(next_path), "c": consent}).encode()).decode().rstrip("=")
    return f"{body}.{auth.sign('state:' + body)}", nonce


def read_state(state: str, cookie_nonce: str) -> dict:
    body, _, sig = state.partition(".")
    if not body or not sig or not secrets.compare_digest(sig, auth.sign("state:" + body)):
        raise GoogleError("Login link is not valid. Please try again.")
    data = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    if time.time() - data.get("t", 0) > STATE_MAX_AGE:
        raise GoogleError("Login took too long. Please try again.")
    if not cookie_nonce or not secrets.compare_digest(str(data.get("n")), cookie_nonce):
        raise GoogleError("Login was started in a different browser. Please try again here.")
    return data


def safe_next(path: str | None) -> str:
    """Only a path inside the web app, never another site."""
    path = (path or "/").strip()
    if not path.startswith("/") or path.startswith("//") or "\\" in path:
        return "/"
    return path[:300]


def auth_url(request_base: str, state: str, consent: bool) -> str:
    params = {
        "client_id": client_id(), "redirect_uri": redirect_uri(request_base), "response_type": "code",
        "scope": SCOPES, "access_type": "offline", "include_granted_scopes": "true", "state": state,
        "prompt": "consent select_account" if consent else "select_account",
    }
    domains = allowed_domains()
    if len(domains) == 1 and not allowed_emails():
        params["hd"] = domains[0]  # Google shows only company accounts
    return f"{AUTH_URL}?{urlencode(params)}"


# ---- callback -----------------------------------------------------------------

def finish(code: str, request_base: str) -> dict:
    """Swap the code for tokens, check who it is, save their Drive access. Returns the user row."""
    r = requests.post(TOKEN_URL, data={
        "code": code, "client_id": client_id(), "client_secret": client_secret(),
        "redirect_uri": redirect_uri(request_base), "grant_type": "authorization_code"}, timeout=TIMEOUT)
    if r.status_code != 200:
        raise GoogleError("Google did not accept the login. Please try again.")
    tok = r.json()
    access = tok.get("access_token", "")
    info = requests.get(USERINFO_URL, headers={"authorization": f"Bearer {access}"}, timeout=TIMEOUT)
    if info.status_code != 200:
        raise GoogleError("Could not read your Google account. Please try again.")
    me = info.json()
    email = str(me.get("email", "")).lower()
    if not email or not me.get("email_verified"):
        raise GoogleError("This Google account has no verified email.")
    if not email_allowed(email):
        raise GoogleError(f"{email} is not allowed. Sign in with your company account.")

    granted = set(str(tok.get("scope", "")).split())
    existing = get_user(email)
    if existing and existing.get("refresh_token") and not _readable(existing["refresh_token"]):
        disconnect(email, revoke=False)  # drop it, so this sign-in asks Google for a new one
        existing = get_user(email)
    refresh = tok.get("refresh_token") or ""
    now = time.time()
    store.execute(
        "INSERT INTO users (email, name, picture, refresh_token, scope, created_at, last_login) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (email) DO UPDATE SET name=EXCLUDED.name, "
        "picture=EXCLUDED.picture, last_login=EXCLUDED.last_login, "
        "refresh_token=COALESCE(NULLIF(EXCLUDED.refresh_token, ''), users.refresh_token), "
        "scope=CASE WHEN EXCLUDED.refresh_token <> '' THEN EXCLUDED.scope ELSE users.scope END",
        (email, str(me.get("name", ""))[:80], str(me.get("picture", ""))[:500],
         _encrypt(refresh) if refresh else "", " ".join(sorted(granted)), now, now))
    if access and DRIVE_SCOPE in granted:
        with _lock:
            _access[email] = (access, now + float(tok.get("expires_in", 3600)) - 60)
    user = get_user(email) or {}
    user["needs_consent"] = not refresh and not (existing and existing.get("refresh_token"))
    return user


# ---- users ------------------------------------------------------------------------

def get_user(email: str) -> dict | None:
    if not email:
        return None
    found = store.rows("SELECT email, name, picture, refresh_token, scope FROM users WHERE email=%s", (email.lower(),))
    return found[0] if found else None


def drive_connected(email: str) -> bool:
    u = get_user(email)
    return bool(u and u.get("refresh_token") and DRIVE_SCOPE in (u.get("scope") or "").split())


def can_create_files(email: str) -> bool:
    """Signed in with Google and allowed the app to make new files (older sign-ins lack it)."""
    u = get_user(email)
    return bool(u and u.get("refresh_token") and FILE_SCOPE in (u.get("scope") or "").split())


def can_edit_drive(email: str) -> bool:
    """Signed in with Google and allowed the app to change their Drive files (older sign-ins lack it)."""
    u = get_user(email)
    return bool(u and u.get("refresh_token") and EDIT_SCOPE in (u.get("scope") or "").split())


API_OFF = re.compile(r"has not been used|is disabled|service_disabled|accessNotConfigured", re.I)


def google_reason(text: str) -> str:
    """Google's own error message from a JSON error body (or the raw text)."""
    try:
        reason = str(json.loads(text).get("error", {}).get("message") or "")
    except (ValueError, AttributeError):
        reason = ""
    return (reason or str(text or ""))[:300]


def api_off_message(text: str) -> str | None:
    """When a Google API is switched off in the Cloud project: what to tell the person."""
    if not API_OFF.search(text or ""):
        return None
    return ("A required API is turned off in Google Cloud (an admin must enable it under 'APIs & Services > Library'): "
            + google_reason(text))


def access_token(email: str) -> str:
    """A fresh access token for this person's Drive, refreshed when needed."""
    email = email.lower()
    with _lock:
        hit = _access.get(email)
    if hit and hit[1] > time.time():
        return hit[0]
    u = get_user(email)
    if not u or not u.get("refresh_token"):
        raise GoogleError("Google Drive is not connected for you. Sign out and sign in with Google again.")
    try:
        refresh = _decrypt(u["refresh_token"])
    except InvalidToken:
        # Saved under another APP_SECRET: forget it, so the next sign-in shows Google's consent screen
        # and saves a fresh one (otherwise Google sends no new refresh token and this repeats forever).
        disconnect(email, revoke=False)
        raise GoogleError("Saved Google access can't be read (the server secret changed). Sign in with Google again.")
    r = requests.post(TOKEN_URL, data={"client_id": client_id(), "client_secret": client_secret(),
                                       "refresh_token": refresh, "grant_type": "refresh_token"}, timeout=TIMEOUT)
    if r.status_code != 200:
        if "invalid_grant" in r.text:
            disconnect(email, revoke=False)
            raise GoogleError("Google access was removed or expired. Sign in with Google again.")
        raise GoogleError(f"Google refused a new access token ({r.status_code}). Try again in a minute.")
    tok = r.json()
    with _lock:
        _access[email] = (tok["access_token"], time.time() + float(tok.get("expires_in", 3600)) - 60)
    return tok["access_token"]


def disconnect(email: str, revoke: bool = True) -> None:
    """Forget this person's Drive access (and tell Google to drop it)."""
    u = get_user(email)
    with _lock:
        _access.pop(email.lower(), None)
    if revoke and u and u.get("refresh_token"):
        try:
            requests.post(REVOKE_URL, data={"token": _decrypt(u["refresh_token"])}, timeout=TIMEOUT)
        except (requests.RequestException, InvalidToken):
            pass
    store.execute("UPDATE users SET refresh_token='', scope='' WHERE email=%s", (email.lower(),))
