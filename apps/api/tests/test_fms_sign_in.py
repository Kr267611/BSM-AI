"""Sheets opened with a person's own Google login, when that login ends (after a server restart without APP_SECRET, or
because Google took it back): the panel says so, and signing in again is all it takes. Only Google itself is pretended;
made-up sheets and names."""
import json
import time
from urllib.parse import parse_qs, urlparse

import pytest
from test_departments import ADMIN, TODAY, roll, run
from test_fms_layout import LAYOUT_A
from test_fms_master_sync import HEAD, row

from app import auth, db, departments as dp, fms_chat, fms_layout, google_login, mydrive, store
from app.errors import ToolInputError

pytestmark = pytest.mark.db
RAVI, BOSS = "ravi@bhaskarsilkmills.in", "boss@bhaskarsilkmills.in"
IDS = ["sheet-one-0001", "sheet-two-0002", "sheet-new-0003"]


class Resp:
    def __init__(self, status, data):
        self.status_code, self._data, self.text = status, data, json.dumps(data)

    def json(self):
        return self._data


@pytest.fixture
def google(client, monkeypatch):
    """Google with a few sheets; `gone`: sheets nobody may open; `opened`: every sheet read."""
    monkeypatch.setenv("ADMIN_EMAILS", ADMIN)
    store.init()
    dp.init()
    for t in ("dept_systems", "departments"):
        db.execute(f"DELETE FROM {t}")
    for t in ("dept_stage_jobs", "dept_weekly_scores"):
        db.execute(f"DELETE FROM warehouse.{t}")
    store.set_setting(dp.MASTER_KEY, {})
    g = {"who": RAVI, "gone": set(), "opened": []}

    def post(url, data=None, timeout=None, **_):
        tok = {"access_token": "AT", "expires_in": 3600, "scope": f"openid email {google_login.DRIVE_SCOPE}"}
        return Resp(200, {**tok, "refresh_token": "RT"} if data.get("grant_type") == "authorization_code" else tok)

    def get(url, params=None, headers=None, timeout=None, **_):
        if url == google_login.USERINFO_URL:
            return Resp(200, {"email": g["who"], "email_verified": True, "name": g["who"].split("@")[0].title() + " Kumar"})
        sid = next(i for i in IDS if i in url)
        g["opened"].append(sid)
        if sid in g["gone"]:
            return Resp(404, {})
        if "batchGet" in url:
            return Resp(200, {"valueRanges": [{"values": LAYOUT_A}]})
        if "/values/" in url:
            return Resp(200, {"values": LAYOUT_A})
        return Resp(200, {"sheets": [{"properties": {"title": "FMS", "gridProperties": {"rowCount": 9, "columnCount": 9}}}]})

    async def shared(*args, **kwargs):
        raise ToolInputError("File not found in the shared folder")
    monkeypatch.setattr(google_login.requests, "post", post)
    monkeypatch.setattr(google_login.requests, "get", get)
    monkeypatch.setattr(dp.mcp_hub, "call", shared)
    monkeypatch.setattr(dp, "_today", lambda: TODAY)
    google_login._access.clear()
    yield g
    google_login._access.clear()
    store.set_setting(dp.MASTER_KEY, {})
    dp.AUTODETECT.update(running=False, step="find", done=0, total=0, found=0, failed=0, connected=0)
    store.execute("DELETE FROM users WHERE email LIKE %s", ("%@bhaskarsilkmills.in",))


def sign_in(client, google, email=RAVI):
    google["who"] = email
    r = client.get("/api/auth/google/start", follow_redirects=False)
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    r = client.get("/api/auth/google/callback", params={"code": "good", "state": state}, follow_redirects=False)
    token = parse_qs(urlparse(r.headers["location"]).fragment)["token"][0]
    return {"authorization": f"Bearer {token}"}


def restart(monkeypatch, n=1):
    """What a server restart without APP_SECRET does: a new secret, and no login kept in memory."""
    monkeypatch.setattr(auth, "APP_SECRET", f"secret after restart {n}".encode())
    google_login._access.clear()


def connected(dept, sid, name, who=RAVI):
    return dp.add_system(dept["id"], name=name, kind="fms", source="mine", spreadsheet_id=sid, tab="",
                         layout=fms_layout.detect(LAYOUT_A), added_by=who)


def waiting_setup(dept, sid, name, who=RAVI):
    s = dp.add_system(dept["id"], name=name, kind="link", link=f"https://docs.google.com/spreadsheets/d/{sid}/edit", added_by=who)
    db.execute("UPDATE dept_systems SET spreadsheet_id=%s, format='FMS' WHERE id=%s", (sid, s["id"]))
    return s


def states():
    return {s["name"]: s["state"] for d in dp.panel()["departments"] for s in d["systems"]}


def soon(check, seconds=8):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


def test_a_lost_login_is_not_a_sheet_that_does_not_open(client, google, monkeypatch):
    sign_in(client, google)
    d = dp.add_department("Production")
    connected(d, IDS[0], "Order FMS")
    connected(d, IDS[1], "Cutting FMS")
    google["gone"].add(IDS[1])
    run(dp.refresh_all())
    assert states() == {"Order FMS": "juda", "Cutting FMS": "sheet_nahi_khuli"}
    restart(monkeypatch)
    run(dp.refresh_all())  # the first read finds the login unreadable, the second finds none
    assert states() == {"Order FMS": "login_gaya", "Cutting FMS": "login_gaya"}
    assert dp.panel()["departments"][0]["counts"]["login_gaya"] == 2


def test_signing_in_again_is_all_it_takes(client, google, monkeypatch):
    sign_in(client, google)
    d = dp.add_department("Production")
    connected(d, IDS[0], "Order FMS")
    connected(d, IDS[1], "Cutting FMS", who=RAVI.upper())
    restart(monkeypatch)
    run(dp.refresh_all())
    assert roll(d["id"])["planned"] == 0 and set(states().values()) == {"login_gaya"}
    sign_in(client, google)
    assert soon(lambda: set(states().values()) == {"juda"} and roll(d["id"])["planned"] > 0)
    assert dp.panel()["sign_in"] == []


def test_only_the_sheets_of_the_person_who_signed_in(client, google, monkeypatch):
    d = dp.add_department("Production")
    connected(d, IDS[0], "Order FMS", who=RAVI)
    connected(d, IDS[1], "Cutting FMS", who=BOSS)
    run(dp.refresh_all())
    assert set(states().values()) == {"login_gaya"}
    sign_in(client, google, RAVI)
    assert soon(lambda: states()["Order FMS"] == "juda")
    assert states()["Cutting FMS"] == "login_gaya" and IDS[1] not in google["opened"]


def test_a_sign_in_that_changes_nothing_reads_nothing(client, google):
    sign_in(client, google, BOSS)
    d = dp.add_department("Production")
    connected(d, IDS[0], "Order FMS", who=BOSS)
    run(dp.refresh_all())
    google["opened"].clear()
    run(dp.login_back(BOSS))      # nothing of theirs waits
    run(dp.login_back(RAVI))      # has connected nothing
    assert google["opened"] == []


def test_a_system_still_to_be_set_up_is_looked_at_again(client, google, monkeypatch):
    d = dp.add_department("Production")
    s = waiting_setup(d, IDS[2], "New FMS")
    p = run(dp.propose(s["id"]))
    assert p["login"] is True and p["opened"] is False
    shown = dp.panel()["departments"][0]["systems"][0]
    assert shown["state"] == "setup_baaki" and shown["proposal"]["login"] is True
    sign_in(client, google)
    assert soon(lambda: "stages" in (dp.panel()["departments"][0]["systems"][0]["proposal"] or {}))
    assert states() == {"New FMS": "setup_baaki"}  # connecting it stays a person's decision


def test_a_sheet_that_is_not_shared_is_no_lost_login(client, google):
    sign_in(client, google)
    d = dp.add_department("Production")
    s = waiting_setup(d, IDS[2], "New FMS")
    google["gone"].add(IDS[2])
    assert "login" not in run(dp.propose(s["id"]))


def test_the_company_list_is_read_again_too(client, google, monkeypatch):
    store.set_setting(dp.MASTER_KEY, {"spreadsheet_id": IDS[0], "tab": "System Details", "source": "mine", "added_by": RAVI,
                                      "last_error": "", "last_sync_at": None})
    monkeypatch.setattr(mydrive, "_sheet_cells", lambda sid, tab: mydrive._get(f"{mydrive.SHEETS}/{sid}") and [
        HEAD, row("Order FMS", "Production", "Roll out", "FMS", IDS[0])])
    assert run(dp.sync_master())["ok"] is False
    assert dp.master()["last_error"] == dp.LOGIN_LOST
    sign_in(client, google)
    assert soon(lambda: "Order FMS" in states()) and dp.master()["last_error"] == ""


def test_the_panel_says_whose_login_is_needed(client, google, monkeypatch):
    sign_in(client, google, ADMIN)
    d = dp.add_department("Production")
    connected(d, IDS[0], "Order FMS", who=ADMIN)
    connected(d, IDS[1], "Cutting FMS", who="gone@bhaskarsilkmills.in")
    waiting_setup(d, IDS[2], "New FMS", who=ADMIN)
    restart(monkeypatch)
    run(dp.refresh_all())
    run(dp.propose(dp.panel()["departments"][0]["systems"][2]["id"]))
    H = {"authorization": "Bearer " + auth.make_token(ADMIN)[0]}
    got = client.get("/api/fms", headers=H).json()["sign_in"]
    assert got == [{"name": f"{ADMIN.split('@')[0].title()} Kumar", "me": True, "sheets": 2, "back": False},
                   {"name": "", "me": False, "sheets": 1, "back": False}]
    google_login.finish("good", "http://testserver")  # signed in, and the sheets not read yet
    assert [x["back"] for x in client.get("/api/fms", headers=H).json()["sign_in"]] == [True, False]
    assert dp.panel(only=set())["sign_in"] == []


def test_systems_never_looked_at_come_first(google, monkeypatch):
    """A few are looked at after each sync: those whose login stays away must not keep new ones waiting for ever."""
    d = dp.add_department("Production")
    waiting = waiting_setup(d, IDS[0], "Old FMS")
    run(dp.propose(waiting["id"]))
    new = waiting_setup(d, IDS[2], "New FMS")
    asked = []

    async def propose(system_id):
        asked.append(system_id)
        return {}
    monkeypatch.setattr(dp, "propose", propose)
    run(dp.autodetect_all(only_new=True, limit=1))
    run(dp.autodetect_all(only_new=True))
    assert asked == [new["id"], new["id"], waiting["id"]]


def test_a_new_login_is_not_thrown_away_with_the_old_one(client, google, monkeypatch):
    """The person signs in while the server is still finding out that the old login is unreadable."""
    sign_in(client, google)
    restart(monkeypatch)
    real = google_login._decrypt

    def slow(text):
        monkeypatch.setattr(google_login, "_decrypt", real)
        store.execute("UPDATE users SET refresh_token=%s, scope=%s WHERE email=%s",
                      (google_login._encrypt("RT-new"), google_login.DRIVE_SCOPE, RAVI))
        return real(text)
    monkeypatch.setattr(google_login, "_decrypt", slow)
    with pytest.raises(google_login.SignInNeeded):
        google_login.access_token(RAVI)
    assert google_login.drive_connected(RAVI) and google_login.access_token(RAVI) == "AT"


def test_ask_fms_knows_the_reason(client, google):
    d = dp.add_department("Production")
    connected(d, IDS[0], "Order FMS")
    s = waiting_setup(d, IDS[2], "New FMS")
    run(dp.refresh_all())
    run(dp.propose(s["id"]))
    by_name = {x["name"]: x["state"] for x in fms_chat.fms_systems({})["systems"]}
    assert by_name == {"Order FMS": "Sign in again", "New FMS": "Setup pending"}
    without = dp.by_system(weeks=1)["without"]
    assert [x["why"] for x in without if x["system"] == "New FMS"] == [
        "Its sheet waits for the Google login of the person who connected it."]


def test_a_look_given_up_before_this_was_known_is_repeated(google):
    """Saved until 2026-12-24 as "sheet won't open", though only the login was missing."""
    d = dp.add_department("Production")
    old, other = waiting_setup(d, IDS[2], "New FMS"), waiting_setup(d, IDS[1], "Cutting FMS")
    for s, why in ((old, "Google Drive is not connected for you. Sign out and sign in with Google again."),
                   (other, "File not found, or this user has no access to it.")):
        db.execute("UPDATE dept_systems SET proposal=%s WHERE id=%s", (json.dumps(
            {"error": f"The sheet did not open. Login of the admin who connected it: {why}", "opened": False, "tabs": []}), s["id"]))
    dp.init()
    assert [s["name"] for s in dp._candidates() if not dp._looked_at(s)] == ["New FMS", "Cutting FMS"]  # an older reader's looks
    p = run(dp.propose(old["id"]))
    dp.init()
    assert json.loads(dp._system(old["id"])["proposal"]) == p  # the answer of today stays


def test_it_waits_for_connect_all_sheets(client, google, monkeypatch):
    d = dp.add_department("Production")
    s = waiting_setup(d, IDS[2], "New FMS")
    run(dp.propose(s["id"]))
    google_login.finish("good", "http://testserver")
    real, slept = dp.asyncio.sleep, []

    async def sleep(seconds):
        slept.append(seconds)
        dp.AUTODETECT["running"] = False
        await real(0)
    dp.AUTODETECT["running"] = True
    monkeypatch.setattr(dp.asyncio, "sleep", sleep)
    run(dp.login_back(RAVI))
    assert slept and "stages" in json.loads(dp._system(s["id"])["proposal"])
