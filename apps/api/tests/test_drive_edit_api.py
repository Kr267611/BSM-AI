"""Drive edit tools, the own-Drive sheet tools and the Drive changes endpoints. Google is faked."""

import asyncio

import pytest

from app import auth, drive_edit, google_login, sheet_edit, store, tools
from drive_fakes import FakeDrive
from tests.sheet_fakes import FakeSheetIO

pytestmark = pytest.mark.db

USER = "deepak@bhaskarsilkmills.in"
OTHER = "boss@bhaskarsilkmills.in"
EDIT = {"mydrive_change_preview", "mydrive_change_apply", "mydrive_sheet_edit_preview", "mydrive_sheet_edit_apply"}


def H(email):
    return {"authorization": "Bearer " + auth.make_token(email)[0]}


@pytest.fixture
def drive(monkeypatch, client):
    fake = FakeDrive()
    monkeypatch.setattr(drive_edit, "_http", fake)
    monkeypatch.setattr(google_login, "can_edit_drive", lambda email: email in (USER, OTHER))
    monkeypatch.setattr(google_login, "drive_connected", lambda email: email in (USER, OTHER))
    sheet_edit.RUN.set({"run_id": "r1", "previews": 0})
    yield fake
    for t in ("drive_plans", "drive_changes", "sheet_plans", "sheet_changes"):
        store.execute(f"DELETE FROM {t} WHERE user_email IN (%s, %s)", (USER, OTHER))


def names(email):
    return {t.spec.name for t in tools.enabled_tools(user_email=email)}


def test_edit_tools_need_google_and_the_switch(drive):
    assert EDIT <= names(USER)
    assert not EDIT & names("")
    store.execute("UPDATE plugins SET enabled=0 WHERE id='drive_edit'")
    try:
        assert not EDIT & names(USER)
    finally:
        store.execute("UPDATE plugins SET enabled=1 WHERE id='drive_edit'")


def test_apply_tools_wait_for_approval_with_a_card(drive, monkeypatch):
    t = tools.DRIVE_EDIT_TOOLS["mydrive_change_apply"]
    assert t.needs_approval and t.fixed_input and t.card and t.on_reject
    assert tools.DRIVE_EDIT_TOOLS["mydrive_sheet_edit_apply"].needs_approval
    assert not tools.DRIVE_EDIT_TOOLS["mydrive_change_preview"].needs_approval
    pid = drive_edit.preview({"actions": [{"action": "trash", "file": "Dec Report"}]}, USER)["plan_id"]
    monkeypatch.setattr(google_login, "can_edit_drive", lambda email: False)
    token = google_login.CURRENT_USER.set(USER)
    try:
        assert t.card({"plan_id": pid})["kind"] == "drive"
        assert "sign in with Google again" in t.precheck({"plan_id": pid})
    finally:
        google_login.CURRENT_USER.reset(token)


def test_a_shared_sheet_plan_cannot_be_applied_as_an_own_sheet(drive):
    io = FakeSheetIO()
    args = {"spreadsheet": "Sample Scoring", "changes": [{"rows": {"match": {"Name": "Asha"}}, "set": {"Score": "82"}}]}
    pid = asyncio.run(sheet_edit.preview(args, io, USER))["plan_id"]
    out = asyncio.run(sheet_edit.apply({"plan_id": pid}, io, USER, source="mine"))
    assert out["status"] == "missing" and io.set_calls == 0
    mine = asyncio.run(sheet_edit.preview(args, io, USER, source="mine"))["plan_id"]
    assert store.rows("SELECT source FROM sheet_plans WHERE plan_id=%s", (mine,))[0]["source"] == "mine"
    assert asyncio.run(sheet_edit.apply({"plan_id": mine}, io, USER, source="mine"))["status"] == "applied"


def test_own_sheet_undo_uses_the_persons_own_drive(drive, monkeypatch, client):
    io = FakeSheetIO()
    monkeypatch.setattr(drive_edit, "UserSheetIO", lambda email: io)
    args = {"spreadsheet": "Sample Scoring", "changes": [{"rows": {"match": {"Name": "Bala"}}, "set": {"Score": "60"}}]}
    pid = asyncio.run(sheet_edit.preview(args, io, USER, source="mine"))["plan_id"]
    asyncio.run(sheet_edit.apply({"plan_id": pid}, io, USER, source="mine"))
    assert io.cell("'Sheet1'!B3") == "60"
    r = client.post(f"/api/sheet-changes/{pid}/undo", headers=H(USER))
    assert r.status_code == 200 and r.json()["status"] == "applied" and io.cell("'Sheet1'!B3") == "45"


def test_drive_changes_list_and_undo_are_per_person(drive, client):
    pid = drive_edit.preview({"actions": [{"action": "rename", "file": "Dec Report", "new_name": "Dec R2"}]},
                             USER)["plan_id"]
    drive_edit.apply({"plan_id": pid}, USER)
    mine = client.get("/api/drive-changes", headers=H(USER)).json()
    row = next(c for c in mine if c["plan_id"] == pid)
    assert row["file_name"] == "Dec Report" and row["before"] == "Dec Report" and row["after"] == "Dec R2"
    assert not any(c["plan_id"] == pid for c in client.get("/api/drive-changes", headers=H(OTHER)).json())
    assert client.post(f"/api/drive-changes/{pid}/undo", headers=H(OTHER)).status_code == 404
    r = client.post(f"/api/drive-changes/{pid}/undo", headers=H(USER))
    assert r.status_code == 200 and r.json()["status"] == "applied"
    assert drive.files["fReport001"]["name"] == "Dec Report"
