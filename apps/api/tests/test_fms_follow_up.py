"""Doer list, reminders, Monday report and My score, through the API (sample grids and sample people, needs Postgres)."""
import asyncio
from datetime import date, datetime

import pytest
from conftest import give_access
from test_fms_layout import LAYOUT_A, LAYOUT_B

from app import auth, db, departments as dp, fms_doers, fms_layout, fms_remind

pytestmark = pytest.mark.db

ADMIN = "boss@bhaskarsilkmills.in"
EDITOR = "suresh@bhaskarsilkmills.in"  # FMS edit on Production only
VIEWER = "viewer@bhaskarsilkmills.in"  # FMS view on Production only
STAFF = "ramesh@bhaskarsilkmills.in"   # chat only
TODAY = date(2026, 12, 7)              # Monday; last full week = 30 Nov - 6 Dec


def H(email):
    return {"authorization": "Bearer " + auth.make_token(email)[0]}


def ok(r):
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def api(client, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", ADMIN)
    for t in ("dept_systems", "departments", "dept_locked_scores", "dept_doers", "dept_heads", "dept_reminders",
              "dept_reports"):
        db.execute(f"DELETE FROM {t}")
    db.execute("DELETE FROM settings WHERE key='fms_reminder_text'")
    for t in ("dept_stage_jobs", "dept_weekly_scores"):
        db.execute(f"DELETE FROM warehouse.{t}")
    grids = {"SA": LAYOUT_A, "SB": LAYOUT_B}

    async def reader(system):
        return [list(r) for r in grids[system["spreadsheet_id"]]]

    async def no_tabs(system):
        return []

    monkeypatch.setattr(dp, "READER", reader)
    monkeypatch.setattr(dp, "TABS", no_tabs)
    monkeypatch.setattr(dp, "_now", lambda: datetime(2026, 12, 7, 11, 0))
    monkeypatch.setattr(dp, "_today", lambda: TODAY)
    client.prod, client.store = dp.add_department("Production"), dp.add_department("Store")
    for dept, sid, name in ((client.prod, "SA", "Order FMS"), (client.store, "SB", "Spare FMS")):
        dp.add_system(dept["id"], name=name, kind="fms", source="shared", spreadsheet_id=sid, tab="",
                      layout=fms_layout.detect(grids[sid]), added_by=ADMIN)
    asyncio.run(dp.refresh_all())
    give_access([EDITOR], {"fms": "edit"}, [client.prod["id"]])
    give_access([VIEWER], {"fms": "view"}, [client.prod["id"]])
    give_access([STAFF], {"chat": "view"}, [])
    yield client
    db.execute("DELETE FROM accounts WHERE email=%s", (VIEWER,))
    give_access()  # the sample people as the other tests expect them


def save(api, doer="CRM team", phone="98765 43210", email="", dept=None, who=ADMIN):
    return api.put("/api/fms/doers", headers=H(who), json={
        "department_id": (dept or api.prod)["id"], "doer": doer, "phone": phone, "email": email})


# ---- doers ------------------------------------------------------------------------------

def test_phone_numbers():
    assert fms_doers.phone("98765 43210") == "919876543210"
    assert fms_doers.phone("+91-98765-43210") == "919876543210"
    assert fms_doers.phone("09876543210") == "919876543210"
    assert fms_doers.phone("") == ""
    assert fms_doers.phone("9876543210.0") == "919876543210"  # a number column copied as decimals
    assert fms_doers.phone("+49 1511 2345678") == "4915112345678"
    for bad in ("12345", "98765abc43210", "1" * 16, "98765432100", "4915112345678", "+91 98765 432101"):
        with pytest.raises(ValueError):
            fms_doers.phone(bad)


def test_doers_come_from_the_sheets_and_keep_their_number(api):
    out = ok(api.get("/api/fms/doers", headers=H(ADMIN)))["departments"]
    assert [d["name"] for d in out] == ["Production", "Store"]
    assert [x["doer"] for x in out[0]["doers"]] == ["CRM team", "Store Team"]
    assert out[0]["doers"][0]["phone"] == "" and out[0]["doers"][0]["late_now"] == 1
    ok(save(api, doer="crm  TEAM", email="Ramesh@BhaskarSilkMills.in"))
    ok(api.put("/api/fms/heads", headers=H(ADMIN), json={"department_id": api.prod["id"], "name": "Sample HOD", "phone": "9000000001"}))
    prod, store = ok(api.get("/api/fms/doers", headers=H(ADMIN)))["departments"]
    crm = prod["doers"][0]
    assert (crm["doer"], crm["phone"], crm["email"]) == ("CRM team", "919876543210", STAFF)
    assert prod["head"] == {"name": "Sample HOD", "phone": "919000000001"}
    assert next(x for x in store["doers"] if x["doer"] == "Store Team")["phone"] == ""  # another department, another person


def test_saving_gives_back_the_saved_values(api):
    out = ok(save(api, phone="9876543210", email=" Ramesh@BhaskarSilkMills.in"))
    assert (out["phone"], out["email"]) == ("919876543210", STAFF)
    out = ok(api.put("/api/fms/heads", headers=H(ADMIN), json={"department_id": api.prod["id"], "name": " Sample  HOD ", "phone": "09000000001"}))
    assert (out["name"], out["phone"]) == ("Sample HOD", "919000000001")


def test_doer_list_is_for_editors_of_that_department(api):
    out = ok(api.get("/api/fms/doers", headers=H(EDITOR)))["departments"]
    assert [d["name"] for d in out] == ["Production"]
    assert save(api, who=EDITOR).status_code == 200
    assert save(api, who=EDITOR, dept=api.store, doer="Store Team").status_code in (403, 404)
    for path in ("/api/fms/doers", "/api/fms/reminders"):
        assert api.get(path, headers=H(VIEWER)).status_code == 403
        assert api.get(path, headers=H(STAFF)).status_code == 403
    assert save(api, who=VIEWER).status_code == 403


def test_bad_values_are_refused(api):
    assert save(api, phone="12345").status_code == 400
    assert save(api, email="not an email").status_code == 400
    r = save(api, doer="Nobody Here")
    assert r.status_code == 400 and "Nobody Here" in r.json()["detail"]


def test_paste_a_table(api):
    text = ("Department\tDoer\tWhatsApp number\tEmail\n"
            "production\tCRM Team\t9876543210\tramesh@bhaskarsilkmills.in\n"
            "Store\tPurchase team\t9876543211\t\n"
            "Store\tNobody\t9876543212\t\n"
            "Ghost\tCRM team\t9876543213\t\n"
            "Production\tStore Team\t123\t\n")
    out = ok(api.post("/api/fms/doers/import", headers=H(ADMIN), json={"text": text}))
    assert out["saved"] == 2
    assert [p["line"] for p in out["problems"]] == [4, 5, 6]
    ok(save(api, phone="+4915112345678"))
    out = ok(api.post("/api/fms/doers/import", headers=H(ADMIN), json={"text": "Production,CRM team,,ramesh@bhaskarsilkmills.in"}))
    assert out["saved"] == 1  # an empty number keeps the saved one, also a foreign one
    out = ok(api.post("/api/fms/doers/import", headers=H(EDITOR), json={"text": "Store,Store Team,9876543214"}))
    assert out["saved"] == 0 and out["problems"][0]["line"] == 1  # not their department


# ---- reminders -----------------------------------------------------------------------------

def test_reminders_for_doers_and_the_head(api):
    ok(save(api))
    ok(api.put("/api/fms/heads", headers=H(ADMIN), json={"department_id": api.prod["id"], "name": "Sample HOD", "phone": "9000000001"}))
    prod = ok(api.get("/api/fms/reminders", headers=H(ADMIN)))["departments"][0]
    crm = next(m for m in prod["messages"] if m["name"] == "CRM team")
    assert (crm["kind"], crm["phone"], crm["jobs"], crm["oldest_days"]) == ("doer", "919876543210", 1, 2)
    assert "CRM team" in crm["text"] and "Order FMS" in crm["text"] and "S1 - CRR" in crm["text"] and "2 days" in crm["text"]
    head = next(m for m in prod["messages"] if m["kind"] == "head")
    assert (head["name"], head["jobs"]) == ("Sample HOD", 1)  # only the job late by 3 days or more
    assert "Store Team" in head["text"]


def test_opened_reminder_is_remembered_for_the_day(api, monkeypatch):
    ok(save(api))
    body = {"department_id": api.prod["id"], "kind": "doer", "name": "CRM team"}
    assert api.post("/api/fms/reminders/opened", headers=H(VIEWER), json=body).status_code == 403
    ok(api.post("/api/fms/reminders/opened", headers=H(EDITOR), json=body))

    def crm():
        prod = ok(api.get("/api/fms/reminders", headers=H(ADMIN)))["departments"][0]
        return next(m for m in prod["messages"] if m["name"] == "CRM team")

    assert crm()["opened"]["by"] == EDITOR
    monkeypatch.setattr(dp, "_today", lambda: date(2026, 12, 8))
    assert crm()["opened"] is None


def test_own_reminder_wording(api):
    url = "/api/fms/reminders/text"
    assert api.put(url, headers=H(ADMIN), json={"doer": "Hello {name}", "head": "{jobs}"}).status_code == 400
    assert api.put(url, headers=H(EDITOR), json={"doer": "{jobs}", "head": "{jobs}"}).status_code == 403
    ok(api.put(url, headers=H(ADMIN), json={"doer": "Namaste {name}, {count} kaam late: {jobs} {odd}", "head": "{jobs}"}))
    ok(save(api))
    prod = ok(api.get("/api/fms/reminders", headers=H(ADMIN)))["departments"][0]
    text = next(m for m in prod["messages"] if m["name"] == "CRM team")["text"]
    assert text.startswith("Namaste CRM team, 1 kaam late: ") and text.endswith("{odd}")


def test_reminders_name_the_sheets_that_were_not_read(api):
    db.execute("UPDATE dept_systems SET last_error='Layout changed' WHERE name='Order FMS'")
    prod, store = ok(api.get("/api/fms/reminders", headers=H(ADMIN)))["departments"]
    assert prod["unread"] == ["Order FMS"] and store["unread"] == []
    db.execute("UPDATE dept_systems SET status='Hold' WHERE name='Order FMS'")
    assert ok(api.get("/api/fms/reminders", headers=H(ADMIN)))["departments"][0]["unread"] == []


def test_long_list_is_cut():
    jobs = [{"system": "Order FMS", "stage": "S1", "row_key": f"L{i}", "doer": "A", "plan": "2026-12-01", "delay_days": 20 - i}
            for i in range(14)]
    text = fms_remind.lines(jobs)
    assert text.count("\n") == fms_remind.MAX_LINES and text.endswith("and 4 more")
    assert text.startswith("1. Order FMS, S1 (L0): 20 days late")


# ---- Monday report ----------------------------------------------------------------------------

def test_report_is_saved_with_the_lock_and_split_by_department(api):
    out = ok(api.get("/api/fms/reports", headers=H(ADMIN)))
    assert out["weeks"] == ["2026-11-30"]
    r = out["report"]
    assert (r["start"], r["end"]) == ("2026-11-30", "2026-12-06")
    prod = next(d for d in r["departments"] if d["name"] == "Production")
    assert prod["score"]["score_pct"] == -62.5 and prod["prev"] is None and prod["late_now"] == 2
    assert {s["system"] for s in r["systems"]} == {"Order FMS", "Spare FMS"}
    assert "Production" in out["text"] and "-62.50" in out["text"]
    mine = ok(api.get("/api/fms/reports", headers=H(VIEWER)))
    assert [d["name"] for d in mine["report"]["departments"]] == ["Production"]
    assert "Store:" not in mine["text"] and "Spare FMS" not in str(mine)


def test_a_department_locked_later_joins_the_saved_report(api, monkeypatch):
    before = ok(api.get("/api/fms/reports", headers=H(ADMIN)))["report"]
    new = dp.add_department("Dispatch")
    dp.add_system(new["id"], name="Gate FMS", kind="fms", source="shared", spreadsheet_id="SA", tab="",
                  layout=fms_layout.detect(LAYOUT_A), added_by=ADMIN)
    monkeypatch.setattr(dp, "_now", lambda: datetime(2026, 12, 8, 11, 0))
    monkeypatch.setattr(dp, "_today", lambda: date(2026, 12, 8))  # every late job is one day older now
    asyncio.run(dp.refresh_all())
    after = ok(api.get("/api/fms/reports", headers=H(ADMIN)))["report"]
    assert after["created_at"] == before["created_at"]
    for part in ("departments", "systems", "doers", "late"):
        assert [x for x in after[part] if x["department_id"] != new["id"]] == before[part]
        assert any(x["department_id"] == new["id"] for x in after[part]) or not before[part]


def test_no_report_yet(api):
    db.execute("DELETE FROM dept_reports")
    assert ok(api.get("/api/fms/reports", headers=H(ADMIN))) == {"weeks": [], "report": None, "text": ""}


# ---- My score ----------------------------------------------------------------------------------

def test_my_score_shows_only_my_own_jobs(api):
    assert ok(api.get("/api/me", headers=H(STAFF)))["my_score"] is False
    assert ok(api.get("/api/my-score", headers=H(STAFF)))["linked"] is False
    ok(save(api, email=STAFF))
    assert ok(api.get("/api/me", headers=H(STAFF)))["my_score"] is True
    out = ok(api.get("/api/my-score", headers=H(STAFF)))
    assert out["linked"] and out["names"] == [{"doer": "CRM team", "department": "Production"}]
    assert out["last_week"]["score"]["planned"] == 3 and out["last_week"]["locked"]["planned"] == 3
    assert [j["doer"] for j in out["late"]] == ["CRM team"]
    assert "Store Team" not in str(out)
    assert ok(api.get("/api/my-score", headers=H(VIEWER)))["linked"] is False


def test_a_system_moved_to_another_department_keeps_its_doers_contacts(api):
    ok(save(api, email=STAFF))
    ok(save(api, doer="Store Team", phone="9000000002"))
    ok(save(api, doer="Store Team", phone="9000000003", dept=api.store))
    db.execute("UPDATE dept_systems SET from_master=1 WHERE name='Order FMS'")
    dp._apply_master([{"name": "Order FMS", "department": "Store", "links": [], "status": "Roll out", "spreadsheet_id": "SA", "scored": False,
                       "format": "FMS", "pc": "", "hod": "", "owner": ""}], ADMIN)
    saved = fms_doers.contacts(api.store["id"])
    assert (saved["crm team"]["phone"], saved["crm team"]["email"]) == ("919876543210", STAFF)
    assert saved["store team"]["phone"] == "919000000003"  # already had a number there
    assert ok(api.get("/api/my-score", headers=H(STAFF)))["last_week"]["score"]["planned"] == 3


def test_deleted_department_leaves_no_people_data(api):
    ok(save(api, email=STAFF))
    ok(api.delete(f"/api/departments/{api.prod['id']}", headers=H(ADMIN)))
    assert db.rows("SELECT * FROM dept_doers") == [] and ok(api.get("/api/my-score", headers=H(STAFF)))["linked"] is False


def test_people_tables_are_closed_to_ai_sql():
    assert {"dept_doers", "dept_heads", "dept_reminders", "dept_reports"} <= db.APP_TABLES
