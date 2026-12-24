"""Pairing the desktop app to a person, with no key to copy (OAuth-for-native-apps pattern).

1. The app makes a random verifier, sends sha256(verifier) as the challenge in a browser link (/link page).
2. The person, signed in with Google in their normal browser, approves: start() stores a one-time code
   for that email and challenge, and the page hands the code to the app over 127.0.0.1.
3. The app calls exchange(code, verifier): only the app that made the challenge knows the verifier, so a
   code sent anywhere else is useless. The code works once, for 5 minutes, and only its hash is stored.
"""

import base64
import hashlib
import re
import secrets
import time

from . import access, auth, db, office_pc, store

LIFE = 300
MAX_OPEN = 5
DESKTOP_VERSION = "0.1.3"
DESKTOP_URL = "https://github.com/Kr267611/BSM-AI/releases/latest/download/BSM-AI-Setup.exe"
# The Android app. Its releases are never GitHub's "latest" (that stays the desktop installer), so name the exact tag.
PHONE_VERSION = "0.2.0"
KINDS = {"pc": "computer", "phone": "phone"}  # device kind -> the access module it needs


def phone_url(version: str = PHONE_VERSION) -> str:
    return f"https://github.com/Kr267611/BSM-AI/releases/download/android-v{version}/BSM-AI.apk"

CHALLENGE = re.compile(r"[A-Za-z0-9_-]{43}")
BAD_LINK = "This link has expired or is not valid. In the BSM AI app, tap 'Connect this PC' or 'Connect this phone' again."

SCHEMA = """
CREATE TABLE IF NOT EXISTS pc_links (code_hash TEXT PRIMARY KEY, challenge TEXT, user_email TEXT, pc TEXT,
    created_at DOUBLE PRECISION);
ALTER TABLE pc_links ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL DEFAULT 'pc';
"""


class LinkError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def init() -> None:
    db.APP_TABLES.add("pc_links")  # the AI's SQL tool must never read these
    with db.connection() as con:
        con.execute(SCHEMA)


def _hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def _b64_sha256(text: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(text.encode()).digest()).decode().rstrip("=")


def start(email: str, challenge: str, pc: str, kind: str = "pc") -> str:
    """A one-time code for this signed-in person and the app's challenge. kind: "pc" (desktop app) or "phone"."""
    if kind not in KINDS:
        raise LinkError(400, "Unknown device kind.")
    email = (email or "").strip().lower()
    pc = (pc or "").strip()
    if not CHALLENGE.fullmatch(challenge or ""):
        raise LinkError(400, "This link is incomplete. In the BSM AI app, tap 'Connect this PC' or 'Connect this phone' again.")
    if not pc or len(pc) > 60 or any(ch in pc for ch in "\r\n\t"):
        raise LinkError(400, "The computer name is not valid.")
    now = time.time()
    store.execute("DELETE FROM pc_links WHERE created_at < %s", (now - LIFE,))
    open_now = store.rows("SELECT COUNT(*) AS n FROM pc_links WHERE user_email=%s", (email,))[0]["n"]
    if open_now >= MAX_OPEN:
        raise LinkError(429, "Too many open links. Please try again in 5 minutes.")
    code = secrets.token_urlsafe(32)
    store.execute("INSERT INTO pc_links (code_hash, challenge, user_email, pc, created_at, kind) "
                  "VALUES (%s,%s,%s,%s,%s,%s)", (_hash(code), challenge, email, pc, now, kind))
    return code


def _full_name(email: str) -> str:
    return access.name_of(email)


def _first_name(email: str) -> str:
    name = _full_name(email)
    return name.split()[0] if name else email.split("@")[0].capitalize()


def exchange(code: str, verifier: str) -> dict:
    """Pair the PC and sign the app in. The code is spent on any use, right verifier or not."""
    found = store.rows("DELETE FROM pc_links WHERE code_hash=%s RETURNING challenge, user_email, pc, created_at, kind",
                       (_hash(code or ""),))
    if not found:
        raise LinkError(400, BAD_LINK)
    link = found[0]
    if link["created_at"] < time.time() - LIFE or not secrets.compare_digest(_b64_sha256(verifier or ""),
                                                                             link["challenge"]):
        raise LinkError(400, BAD_LINK)
    email = link["user_email"]
    who = access.person(email)  # may have changed since they clicked "Yes, connect"
    kind = link["kind"] if link["kind"] in KINDS else "pc"
    if not who or not who.can(KINDS[kind]):
        raise LinkError(403, access.NO_ACCESS)
    noun = "phone" if kind == "phone" else "PC"
    device = office_pc.create_device(f"{_first_name(email)}'s {noun} ({link['pc']})", owner=email, kind=kind)
    return {"device_id": device["id"], "device_key": device["key"], "token": auth.make_token(email)[0],
            "email": email, "name": device["name"], "user_name": _full_name(email)}
