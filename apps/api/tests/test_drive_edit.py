"""Drive edit: plan -> card -> apply -> log -> undo, on a fake Drive. Google is never called."""

import pytest

from app import drive_edit, google_login, store
from drive_fakes import GDOC, FakeDrive

pytestmark = pytest.mark.db

USER = "deepak@bhaskarsilkmills.in"
OTHER = "boss@bhaskarsilkmills.in"


@pytest.fixture
def drive(monkeypatch, client):  # client: app start-up makes the tables
    fake = FakeDrive()
    monkeypatch.setattr(drive_edit, "_http", fake)
    monkeypatch.setattr(google_login, "can_edit_drive", lambda email: True)
    yield fake
    for t in ("drive_plans", "drive_changes", "sheet_plans", "sheet_changes"):
        store.execute(f"DELETE FROM {t} WHERE user_email IN (%s, %s)", (USER, OTHER))


def plan(actions, user=USER):
    out = drive_edit.preview({"actions": actions}, user)
    assert out["status"] == "ready", out
    return out["plan_id"]


def changes(plan_id):
    return store.rows("SELECT * FROM drive_changes WHERE plan_id=%s ORDER BY id", (plan_id,))


def test_rename_then_undo(drive):
    pid = plan([{"action": "rename", "file": "Dec Report", "new_name": "Dec Report final"}])
    row = drive_edit.card(pid, USER)["actions"][0]
    assert (row["before"], row["after"]) == ("Dec Report", "Dec Report final")
    assert drive.files["fReport001"]["name"] == "Dec Report"  # nothing before approval
    out = drive_edit.apply({"plan_id": pid}, USER)
    assert out["status"] == "applied" and drive.files["fReport001"]["name"] == "Dec Report final"
    assert [c["action"] for c in changes(pid)] == ["rename"]
    assert drive_edit.undo(pid, USER)["status"] == "applied"
    assert drive.files["fReport001"]["name"] == "Dec Report"
    assert drive_edit.undo(pid, USER)["status"] == "already_undone"


def test_trash_goes_to_trash_never_deleted(drive):
    pid = plan([{"action": "trash", "file": "Rate list.pdf"}])
    assert drive_edit.apply({"plan_id": pid}, USER)["status"] == "applied"
    assert drive.files["fPdf000001"]["trashed"] is True
    assert all(c[0] != "DELETE" for c in drive.calls)
    drive_edit.undo(pid, USER)
    assert drive.files["fPdf000001"]["trashed"] is False


def test_restore_finds_the_file_in_trash(drive):
    drive.add("fOld000001", "Old quote", GDOC, trashed=True)
    pid = plan([{"action": "restore", "file": "Old quote"}])
    drive_edit.apply({"plan_id": pid}, USER)
    assert drive.files["fOld000001"]["trashed"] is False


def test_move_then_undo(drive):
    pid = plan([{"action": "move", "file": "Dec Report", "folder": "Archive"}])
    assert drive_edit.card(pid, USER)["actions"][0]["after"] == "Archive"
    drive_edit.apply({"plan_id": pid}, USER)
    assert drive.files["fReport001"]["parents"] == ["fArchive01"]
    drive_edit.undo(pid, USER)
    assert drive.files["fReport001"]["parents"] == ["fRoot00001"]


def test_needs_new_google_permission(drive, monkeypatch):
    monkeypatch.setattr(google_login, "can_edit_drive", lambda email: False)
    out = drive_edit.preview({"actions": [{"action": "trash", "file": "Dec Report"}]}, USER)
    assert out["status"] == "not_allowed" and "sign in with Google again" in out["message"]
    assert drive_edit.can_edit(USER) and drive_edit.can_edit("")


def test_file_changed_after_card_is_not_touched(drive):
    pid = plan([{"action": "rename", "file": "Dec Report", "new_name": "New"}])
    drive.files["fReport001"]["name"] = "Someone renamed it"
    out = drive_edit.apply({"plan_id": pid}, USER)
    assert out["status"] == "stale"
    assert drive.files["fReport001"]["name"] == "Someone renamed it" and not changes(pid)


def test_same_name_asks_which_file(drive):
    drive.add("fNotesAAA1", "Notes", GDOC)
    drive.add("fNotesBBB1", "Notes", GDOC)
    out = drive_edit.preview({"actions": [{"action": "trash", "file": "Notes"}]}, USER)
    assert out["status"] == "needs_input" and out["reason"] == "file_ambiguous"
    assert any("fNotesAAA1" in o for o in out["options"]) and any("fNotesBBB1" in o for o in out["options"])
    assert drive_edit.preview({"actions": [{"action": "trash", "file": "fNotesBBB1"}]}, USER)["status"] == "ready"


def test_doc_replace_is_tied_to_the_revision_on_the_card(drive):
    pid = plan([{"action": "doc_replace", "file": "Rate note", "find": "Rate 100", "replace": "Rate 120"}])
    row = drive_edit.card(pid, USER)["actions"][0]
    assert row["count"] == 2 and row["before"] == "Rate 100" and row["after"] == "Rate 120"
    out = drive_edit.apply({"plan_id": pid}, USER)
    assert out["status"] == "applied" and drive.files["fDoc000001"]["text"] == "Rate 120 per metre. Rate 120 final."
    update = next(c for c in drive.calls if c[1].endswith(":batchUpdate"))
    assert update[3]["writeControl"] == {"requiredRevisionId": "r1"}
    assert drive_edit.undo(pid, USER)["status"] == "not_undoable"

    pid = plan([{"action": "doc_append", "file": "Rate note", "text": "Approved."}])
    drive.files["fDoc000001"]["rev"] = "edited-by-someone"
    assert drive_edit.apply({"plan_id": pid}, USER)["status"] == "stale"
    assert "Approved." not in drive.files["fDoc000001"]["text"]


def test_doc_text_must_exist_and_only_google_docs(drive):
    out = drive_edit.preview({"actions": [{"action": "doc_replace", "file": "Rate note", "find": "zzz",
                                           "replace": "y"}]}, USER)
    assert out["status"] == "needs_input" and out["reason"] == "text_not_found"
    out = drive_edit.preview({"actions": [{"action": "doc_append", "file": "Rate list.pdf", "text": "x"}]}, USER)
    assert out["status"] == "needs_input" and out["reason"] == "not_a_doc"


def test_no_rights_at_google_changes_nothing(drive):
    drive.deny.add("fReport001")
    pid = plan([{"action": "trash", "file": "Dec Report"}])
    out = drive_edit.apply({"plan_id": pid}, USER)
    assert out["status"] == "failed" and "permission" in out["message"]
    assert drive.files["fReport001"]["trashed"] is False and not changes(pid)


def test_two_actions_stop_at_the_first_failure(drive):
    drive.deny.add("fPdf000001")
    pid = plan([{"action": "rename", "file": "Dec Report", "new_name": "Dec v2"},
                {"action": "trash", "file": "Rate list.pdf"}])
    out = drive_edit.apply({"plan_id": pid}, USER)
    assert out["status"] == "partial" and out["done"] == 1
    assert [c["action"] for c in changes(pid)] == ["rename"]


def test_double_approve_runs_once(drive):
    pid = plan([{"action": "rename", "file": "Dec Report", "new_name": "Once"}])
    first = drive_edit.apply({"plan_id": pid}, USER)
    again = drive_edit.apply({"plan_id": pid}, USER)
    assert again == first
    assert sum(1 for c in drive.calls if c[0] == "PATCH") == 1


def test_other_user_cannot_apply_or_undo(drive):
    pid = plan([{"action": "rename", "file": "Dec Report", "new_name": "Mine"}])
    assert drive_edit.apply({"plan_id": pid}, OTHER)["status"] == "missing"
    drive_edit.apply({"plan_id": pid}, USER)
    assert drive_edit.undo(pid, OTHER)["status"] == "missing"
    assert drive.files["fReport001"]["name"] == "Mine"


def test_rejected_or_old_card_does_nothing(drive):
    pid = plan([{"action": "trash", "file": "Dec Report"}])
    drive_edit.reject(pid)
    assert drive_edit.apply({"plan_id": pid}, USER)["status"] == "rejected"
    pid = plan([{"action": "trash", "file": "Dec Report"}])
    store.execute("UPDATE drive_plans SET expires_at=0 WHERE plan_id=%s", (pid,))
    assert drive_edit.apply({"plan_id": pid}, USER)["status"] == "expired"
    assert drive.files["fReport001"]["trashed"] is False


def test_limits(drive):
    many = [{"action": "rename", "file": "Dec Report", "new_name": f"n{i}"} for i in range(21)]
    assert drive_edit.preview({"actions": many}, USER)["status"] == "needs_input"
    out = drive_edit.preview({"actions": [{"action": "delete_forever", "file": "Dec Report"}]}, USER)
    assert out["status"] == "needs_input" and out["reason"] == "action"


def test_card_shows_only_your_own_plan(drive):
    pid = plan([{"action": "trash", "file": "Dec Report"}])
    assert drive_edit.card(pid, USER)["count"] == 1
    assert drive_edit.card(pid, OTHER) is None


def test_google_errors_are_explained():
    off = drive_edit.HttpError(403, '{"error": {"message": "Google Docs API has not been used in project 1 before '
                                    'or it is disabled.", "status": "PERMISSION_DENIED"}}')
    assert "Google Cloud" in drive_edit._explain(off) and "ijazat" not in drive_edit._explain(off)
    odd = drive_edit.HttpError(400, '{"error": {"message": "Invalid requests[0].replaceAllText"}}')
    assert "Invalid requests[0].replaceAllText" in drive_edit._explain(odd)
