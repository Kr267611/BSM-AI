"""Departments API: admin only; sheets come from a fake reader (sample grids)."""
from datetime import date

import pytest
from test_fms_layout import LAYOUT_A

from app import auth, db, departments as dp
from app.errors import ToolInputError

pytestmark = pytest.mark.db

ADMIN = "boss@bhaskarsilkmills.in"
USER = "ramesh@bhaskarsilkmills.in"


def H(email):
    return {"authorization": "Bearer " + auth.make_token(email)[0]}


@pytest.fixture
def api(client, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", ADMIN)
    for t in ("dept_systems", "departments"):
        db.execute(f"DELETE FROM {t}")
    for t in ("dept_stage_jobs", "dept_weekly_scores"):
        db.execute(f"DELETE FROM warehouse.{t}")
    seen = []

    async def reader(system):
        seen.append(system)
        if system["spreadsheet_id"] == "BAD":
            raise ToolInputError("Ye file shared BSM AI folder mein nahi hai")
        if system["spreadsheet_id"] == "PLAIN":
            return [["Lot", "Party"], ["L1", "Party A"]]
        return [list(r) for r in LAYOUT_A]

    monkeypatch.setattr(dp, "READER", reader)
    monkeypatch.setattr(dp, "_today", lambda: date(2026, 12, 10))
    client.seen = seen
    return client


def test_non_admin_gets_403(api):
    h = H(USER)
    calls = [("get", "/api/departments"), ("post", "/api/departments"), ("patch", "/api/departments/x"),
             ("delete", "/api/departments/x"), ("get", "/api/departments/x"), ("post", "/api/departments/systems/preview"),
             ("post", "/api/departments/x/systems"), ("delete", "/api/departments/systems/x"),
             ("get", "/api/departments/x/jobs"), ("post", "/api/departments/refresh"),
             ("get", "/api/departments/settings"), ("put", "/api/departments/settings")]
    for method, url in calls:
        kw = {} if method in ("get", "delete") else {"json": {}}
        assert getattr(api, method)(url, headers=h, **kw).status_code == 403, url


def test_create_and_list_departments(api):
    h = H(ADMIN)
    r = api.post("/api/departments", json={"name": "Production"}, headers=h)
    assert r.status_code == 200
    assert api.post("/api/departments", json={"name": "production"}, headers=h).status_code == 400
    d = r.json()
    api.post("/api/departments", json={"name": "Store"}, headers=h)
    assert api.patch(f"/api/departments/{d['id']}", json={"name": "Production Unit"}, headers=h).status_code == 200
    names = [c["name"] for c in api.get("/api/departments", headers=h).json()["departments"]]
    assert names == ["Production Unit", "Store"]
    assert api.get("/api/departments/nope", headers=h).status_code == 404
    assert api.delete(f"/api/departments/{d['id']}", headers=h).status_code == 200
    assert len(api.get("/api/departments", headers=h).json()["departments"]) == 1


def test_preview_bad_sheet_400(api):
    h = H(ADMIN)
    r = api.post("/api/departments/systems/preview", json={"spreadsheet_id": "PLAIN", "source": "shared"}, headers=h)
    assert r.status_code == 400 and "Stage blocks nahi mile" in r.json()["detail"]
    r = api.post("/api/departments/systems/preview", json={"spreadsheet_id": "BAD", "source": "shared"}, headers=h)
    assert r.status_code == 400 and "shared BSM AI folder" in r.json()["detail"]


def test_add_system_and_read_scores(api):
    h = H(ADMIN)
    d = api.post("/api/departments", json={"name": "Production"}, headers=h).json()
    pv = api.post("/api/departments/systems/preview", json={"spreadsheet_id": "SA", "source": "mine"}, headers=h).json()
    assert [s["name"] for s in pv["stages"]] == ["S1 - CRR", "S2 - Dispatch"] and pv["jobs"] == 4
    assert api.seen[-1]["added_by"] == ADMIN and api.seen[-1]["source"] == "mine"
    r = api.post(f"/api/departments/{d['id']}/systems", headers=h, json={
        "name": "Order FMS", "kind": "fms", "source": "mine", "spreadsheet_id": "SA", "layout": pv["layout"]})
    assert r.status_code == 200 and r.json()["refresh"]["ok"] is True
    det = api.get(f"/api/departments/{d['id']}", headers=h).json()
    assert det["score"]["planned"] == 4 and det["systems"][0]["name"] == "Order FMS"
    jobs = api.get(f"/api/departments/{d['id']}/jobs", params={"late": "true"}, headers=h).json()
    assert [j["delay_days"] for j in jobs] == [6, 5]
    assert api.post("/api/departments/refresh", headers=h).status_code == 200
    sid = det["systems"][0]["id"]
    assert api.delete(f"/api/departments/systems/{sid}", headers=h).status_code == 200
    assert api.get(f"/api/departments/{d['id']}", headers=h).json()["systems"] == []


def test_add_system_bad_input_400(api):
    h = H(ADMIN)
    d = api.post("/api/departments", json={"name": "Production"}, headers=h).json()
    r = api.post(f"/api/departments/{d['id']}/systems", headers=h, json={"name": "x", "kind": "fms", "spreadsheet_id": "SA"})
    assert r.status_code == 400


def test_settings_roundtrip(api):
    h = H(ADMIN)
    assert api.get("/api/departments/settings", headers=h).json() == {"week_start": 0, "yellow": -10, "red": -25}
    r = api.put("/api/departments/settings", json={"week_start": 0, "yellow": -15, "red": -30}, headers=h)
    assert r.status_code == 200 and r.json()["yellow"] == -15
    assert api.put("/api/departments/settings", json={"week_start": 9, "yellow": -15, "red": -30}, headers=h).status_code == 400
    api.put("/api/departments/settings", json={"week_start": 0, "yellow": -10, "red": -25}, headers=h)
