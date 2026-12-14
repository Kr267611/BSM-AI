"""Plans, apply, reconcile, log and Undo for sheet edits (needs Postgres)."""
import asyncio
import time

import pytest

from app import google_login, sheet_edit, store
from tests.sheet_fakes import FakeSheetIO

pytestmark = pytest.mark.db
WHO = "staff@example.com"


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    store.init()
    monkeypatch.setattr(google_login, "drive_connected", lambda email: email == WHO)
    sheet_edit.RUN.set({"run_id": "r1", "previews": 0})
    yield
    for t in ("sheet_plans", "sheet_changes"):
        store.execute(f"DELETE FROM {t} WHERE user_email IN (%s, %s, '')", (WHO, "other@example.com"))


def go(coro):
    return asyncio.run(coro)


def preview(io, **change):
    args = {"spreadsheet": "Sample Scoring", "changes": [change or {"rows": {"match": {"Name": "Asha"}}, "set": {"Score": "82"}}]}
    return go(sheet_edit.preview(args, io, WHO))


def apply(io, plan_id, who=WHO):
    return go(sheet_edit.apply({"plan_id": plan_id}, io, who))


def test_preview_saves_plan_and_steps():
    io = FakeSheetIO()
    out = preview(io)
    assert out["status"] == "ready" and out["count"] == 1
    assert out["rows"][0]["after"] == "82" and out["rows"][0]["before_value"] == "75"
    assert store.rows("SELECT status FROM sheet_plans WHERE plan_id=%s", (out["plan_id"],))[0]["status"] == "pending"
    assert "Sheet padh raha hun: Sample Scoring › Sheet1" in out["steps"]
    assert "Rows mili: Asha (row 2)" in out["steps"]


def test_preview_two_sheets_same_name_needs_input():
    io = FakeSheetIO()
    io.sheets["s2"] = {"name": "Sample Scoring 2025", "tabs": {"Sheet1": [["Name"]]}}
    out = go(sheet_edit.preview({"spreadsheet": "Scoring", "changes": [
        {"rows": {"match": {"Name": "Asha"}}, "set": {"Score": "82"}}]}, io, WHO))
    assert out["status"] == "needs_input" and out["reason"] == "sheet_ambiguous"
    assert sorted(out["options"]) == ["Sample Scoring", "Sample Scoring 2025"]


def test_preview_exact_name_wins_over_partial():
    io = FakeSheetIO()
    io.sheets["s2"] = {"name": "Sample Scoring 2025", "tabs": {"Sheet1": [["Name"]]}}
    out = go(sheet_edit.preview({"spreadsheet": "sample scoring", "changes": [
        {"rows": {"match": {"Name": "Asha"}}, "set": {"Score": "82"}}]}, io, WHO))
    assert out["status"] == "ready" and out["spreadsheet"] == "Sample Scoring"


def test_fourth_preview_in_run_refused():
    io = FakeSheetIO()
    for _ in range(3):
        assert preview(io)["status"] == "ready"
    out = preview(io)
    assert out["status"] == "needs_input" and out["reason"] == "too_many_previews"


def test_apply_writes_logs_and_reads_back():
    io = FakeSheetIO()
    plan = preview(io)
    out = apply(io, plan["plan_id"])
    assert out["status"] == "applied" and out["written"] == 1 and out["errors"] == []
    assert io.cell("Sheet1!B2") == "82"
    log = store.rows("SELECT * FROM sheet_changes WHERE plan_id=%s", (plan["plan_id"],))
    assert [(r["cell"], r["before_value"], r["after"], r["user_email"]) for r in log] == [("'Sheet1'!B2", "75", "82", WHO)]
    assert store.rows("SELECT status FROM sheet_plans WHERE plan_id=%s", (plan["plan_id"],))[0]["status"] == "applied"
    assert "Likh diya: 1 cells" in out["steps"]


def test_apply_password_user_not_allowed():
    io = FakeSheetIO()
    out = apply(io, preview(io)["plan_id"], who="")
    assert out["status"] == "not_allowed" and out["message"] == "Sheet badalne ke liye Google se login karo"
    assert io.cell("Sheet1!B2") == "75"


def test_apply_without_drive_not_allowed():
    io = FakeSheetIO()
    out = apply(io, preview(io)["plan_id"], who="other@example.com")
    assert out["status"] == "not_allowed" and out["message"] == "Pehle Connectors page pe apni Google Drive jodo"
    assert io.cell("Sheet1!B2") == "75"


def test_apply_stale_when_sheet_changed():
    io = FakeSheetIO()
    plan = preview(io)
    io.put("Sheet1!B2", "77")
    out = apply(io, plan["plan_id"])
    assert out["status"] == "stale" and io.set_calls == 0 and io.cell("Sheet1!B2") == "77"
    assert "Sheet badal gayi thi, naya card banao" in out["steps"]


def test_apply_expired():
    io = FakeSheetIO()
    plan = preview(io)
    store.execute("UPDATE sheet_plans SET expires_at=%s WHERE plan_id=%s", (time.time() - 1, plan["plan_id"]))
    out = apply(io, plan["plan_id"])
    assert out["status"] == "expired" and io.set_calls == 0


def test_apply_twice_returns_same_receipt():
    io = FakeSheetIO()
    plan = preview(io)
    first, second = apply(io, plan["plan_id"]), apply(io, plan["plan_id"])
    assert first == second and io.set_calls == 1


def test_timeout_after_write_reconciles_applied():
    io = FakeSheetIO()
    plan = preview(io)
    io.fail = "after"
    out = apply(io, plan["plan_id"])
    assert out["status"] == "applied" and io.set_calls == 1
    assert store.rows("SELECT count(*) AS n FROM sheet_changes WHERE plan_id=%s", (plan["plan_id"],))[0]["n"] == 1


def test_timeout_before_write_marks_stale():
    io = FakeSheetIO()
    plan = preview(io)
    io.fail = "before"
    out = apply(io, plan["plan_id"])
    assert out["status"] == "stale" and io.set_calls == 1 and io.cell("Sheet1!B2") == "75"


def test_partial_write_marks_unknown():
    io = FakeSheetIO()
    plan = preview(io, rows={"where": "Score < 50"}, set={"Status": "Low"})
    io.fail = "partial"
    out = apply(io, plan["plan_id"])
    assert out["status"] == "unknown" and io.set_calls == 1
    assert out["changed_cells"] == ["'Sheet1'!C3"]


def test_log_failure_after_write_retries_log_only(monkeypatch):
    io = FakeSheetIO()
    plan = preview(io)
    real, calls = sheet_edit._insert_changes, []

    def flaky(*a):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("db hiccup")
        return real(*a)

    monkeypatch.setattr(sheet_edit, "_insert_changes", flaky)
    out = apply(io, plan["plan_id"])
    assert out["status"] == "applied" and io.set_calls == 1 and len(calls) == 2


def test_readback_errors_reported(monkeypatch):
    io = FakeSheetIO()
    plan = preview(io, rows={"match": {"Name": "Bala"}}, set={"Total": "=Z99/0"})
    real_get = io.get

    async def get(sid, ranges):
        out = await real_get(sid, ranges)
        if io.set_calls:
            for r in out["ranges"]:
                r["values"] = [["#REF!" if v == "CALC" else v for v in row] for row in r["values"]]
        return out

    io.get = get
    out = apply(io, plan["plan_id"])
    assert out["status"] == "applied" and out["errors"] == [{"cell": "'Sheet1'!D3", "value": "#REF!"}]


def test_reject_marks_plan():
    io = FakeSheetIO()
    plan = preview(io)
    sheet_edit.reject(plan["plan_id"])
    assert apply(io, plan["plan_id"])["status"] == "rejected" and io.set_calls == 0


def test_card_from_saved_plan():
    io = FakeSheetIO()
    plan = preview(io)
    card = sheet_edit.card(plan["plan_id"])
    assert card["spreadsheet"] == "Sample Scoring" and card["count"] == 1 and card["rows"][0]["key"] == "Asha"


def test_undo_restores_formula_and_marks_undone():
    io = FakeSheetIO()
    plan = preview(io, rows={"match": {"Name": "Asha"}}, set={"Total": "5"})
    apply(io, plan["plan_id"])
    assert io.cell("Sheet1!D2") == "5"
    out = go(sheet_edit.undo(plan["plan_id"], io, WHO))
    assert out["status"] == "applied" and io.cell("Sheet1!D2") == "=B2*2"
    assert store.rows("SELECT undone_at FROM sheet_changes WHERE plan_id=%s AND undo_of IS NULL",
                      (plan["plan_id"],))[0]["undone_at"]
    assert go(sheet_edit.undo(plan["plan_id"], io, WHO))["status"] == "already_undone"


def test_undo_refused_if_changed_since():
    io = FakeSheetIO()
    plan = preview(io)
    apply(io, plan["plan_id"])
    io.put("Sheet1!B2", "90")
    out = go(sheet_edit.undo(plan["plan_id"], io, WHO))
    assert out["status"] == "stale" and io.cell("Sheet1!B2") == "90"


def test_undo_new_row_clears_cells():
    io = FakeSheetIO()
    plan = preview(io, rows={"new_row": True}, set={"Name": "Dev", "Score": "70"})
    apply(io, plan["plan_id"])
    assert io.cell("Sheet1!A5") == "Dev"
    go(sheet_edit.undo(plan["plan_id"], io, WHO))
    assert io.cell("Sheet1!A5") == "" and io.cell("Sheet1!B5") == ""


def test_undo_not_allowed_without_drive():
    io = FakeSheetIO()
    plan = preview(io)
    apply(io, plan["plan_id"])
    assert go(sheet_edit.undo(plan["plan_id"], io, ""))["status"] == "not_allowed"
