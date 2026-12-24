"""Departments API: admin only; sheets come from a fake reader (sample grids)."""
from datetime import date

import pytest
import fms_fakes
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

    async def tabs(system):
        if system["spreadsheet_id"] == "BAD":
            raise ToolInputError("Ye file shared BSM AI folder mein nahi hai")
        return ["FMS"]

    monkeypatch.setattr(dp, "READER", reader)
    monkeypatch.setattr(dp, "HEADS", fms_fakes.heads)
    monkeypatch.setattr(dp, "TABS", tabs)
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
    assert r.status_code == 400 and "No stage blocks found" in r.json()["detail"]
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


def test_panel_states(api):
    import asyncio
    from app import fms_layout
    h = H(ADMIN)
    d = dp.add_department("Production")
    lay = fms_layout.detect(LAYOUT_A)
    juda = dp.add_system(d["id"], name="Juda FMS", kind="fms", spreadsheet_id="OK", layout=lay, added_by=ADMIN)
    bad = dp.add_system(d["id"], name="Bad FMS", kind="fms", spreadsheet_id="BAD", layout=lay, added_by=ADMIN)
    moved = dp.add_system(d["id"], name="Moved FMS", kind="fms", spreadsheet_id="PLAIN", layout=lay, added_by=ADMIN)
    dp.add_system(d["id"], name="New FMS", kind="link", spreadsheet_id="NEW", added_by=ADMIN, format="FMS")
    dp.add_system(d["id"], name="Looker", kind="link", link="https://lookerstudio.google.com/x", added_by=ADMIN)
    dp.add_system(d["id"], name="Old FMS", kind="link", spreadsheet_id="OLD", added_by=ADMIN, status="Hold")
    for s in (juda, bad, moved):
        asyncio.run(dp.refresh_system(s["id"]))
    r = api.get("/api/fms", headers=h)
    assert r.status_code == 200
    dept = r.json()["departments"][0]
    assert dept["counts"] == {"juda": 1, "setup_baaki": 1, "login_gaya": 0, "sheet_nahi_khuli": 1, "layout_badla": 1,
                              "sirf_link": 1, "band": 1}
    states = {s["name"]: s["state"] for s in dept["systems"]}
    assert states == {"Juda FMS": "juda", "Bad FMS": "sheet_nahi_khuli", "Moved FMS": "layout_badla",
                      "New FMS": "setup_baaki", "Looker": "sirf_link", "Old FMS": "band"}
    assert (dept["match"], dept["mismatch"]) == (0, 0)
    assert api.get("/api/fms", headers=H(USER)).status_code == 403


def test_setup_route(api):
    h = H(ADMIN)
    d = dp.add_department("Production")
    s = dp.add_system(d["id"], name="New FMS", kind="link", spreadsheet_id="NEW", added_by=ADMIN)
    from app import fms_layout
    body = {"source": "shared", "spreadsheet_id": "NEW", "tab": "", "layout": fms_layout.detect(LAYOUT_A)}
    assert api.put(f"/api/fms/systems/{s['id']}/setup", json=body, headers=H(USER)).status_code == 403
    r = api.put(f"/api/fms/systems/{s['id']}/setup", json=body, headers=h)
    assert r.status_code == 200 and r.json()["refresh"]["ok"]
    sys_ = next(x for x in api.get("/api/fms", headers=h).json()["departments"][0]["systems"] if x["id"] == s["id"])
    assert sys_["state"] == "juda" and sys_["skill_id"] == f"sys-{s['id']}"
    bad = {**body, "layout": {"stages": []}}
    assert api.put(f"/api/fms/systems/{s['id']}/setup", json=bad, headers=h).status_code == 400


def test_setup_with_unreadable_sheet_records_error(api):
    d = dp.add_department("Production")
    s = dp.add_system(d["id"], name="Bad FMS", kind="link", spreadsheet_id="BAD", added_by=ADMIN)
    from app import fms_layout
    body = {"source": "shared", "spreadsheet_id": "BAD", "tab": "", "layout": fms_layout.detect(LAYOUT_A)}
    r = api.put(f"/api/fms/systems/{s['id']}/setup", json=body, headers=H(ADMIN))
    assert r.status_code == 200 and not r.json()["refresh"]["ok"]
    sys_ = api.get("/api/fms", headers=H(ADMIN)).json()["departments"][0]["systems"][0]
    assert sys_["state"] == "sheet_nahi_khuli"


def test_skill_redraft_route(api):
    from app import fms_layout
    h = H(ADMIN)
    d = dp.add_department("Production")
    s = dp.add_system(d["id"], name="New FMS", kind="link", spreadsheet_id="NEW", added_by=ADMIN)
    body = {"source": "shared", "spreadsheet_id": "NEW", "tab": "", "layout": fms_layout.detect(LAYOUT_A)}
    api.put(f"/api/fms/systems/{s['id']}/setup", json=body, headers=h)
    sk = f"sys-{s['id']}"
    db.execute("UPDATE skills SET content='purana', edited=1 WHERE id=%s", (sk,))
    assert api.post(f"/api/fms/systems/{s['id']}/skill/redraft", headers=H(USER)).status_code == 403
    r = api.post(f"/api/fms/systems/{s['id']}/skill/redraft", headers=h)
    assert r.status_code == 200 and "CRM team" in r.json()["content"] and r.json()["edited"] is False


def test_adding_fms_system_drafts_skill(api):
    from app import fms_layout, store
    h = H(ADMIN)
    d = api.post("/api/departments", json={"name": "Production"}, headers=h).json()
    body = {"name": "Order FMS", "kind": "fms", "source": "shared", "spreadsheet_id": "OK", "tab": "",
            "layout": fms_layout.detect(LAYOUT_A)}
    s = api.post(f"/api/departments/{d['id']}/systems", json=body, headers=h).json()["system"]
    assert store.get_skill(f"sys-{s['id']}") is not None



def test_weak_spots_route_shows_own_departments_only(api):
    from conftest import give_access
    from app import fms_layout
    h = H(ADMIN)
    d = dp.add_department("Production")
    other = dp.add_department("Store")
    s = dp.add_system(d["id"], name="Order FMS", kind="fms", source="shared", spreadsheet_id="SA", tab="",
                      layout=fms_layout.detect(LAYOUT_A), added_by=ADMIN)
    assert api.post("/api/departments/refresh", headers=h).status_code == 200
    assert api.get("/api/fms/weak-spots", headers=H(USER)).status_code == 403
    r = api.get("/api/fms/weak-spots", params={"weeks": 1}, headers=h).json()
    assert [x["system"] for x in r["systems"]] == ["Order FMS"] and r["few"] == 2 and r["min_jobs"] == 5
    assert api.get("/api/fms/weak-spots", params={"weeks": 12}, headers=h).status_code == 400
    jobs = api.get(f"/api/departments/{d['id']}/jobs", headers=h,
                   params={"system": s["id"], "week": "2026-11-09", "weeks": 4, "stage": "S1 - CRR"}).json()
    assert len(jobs) == 3 and {j["stage"] for j in jobs} == {"S1 - CRR"}
    viewer = "viewer@bhaskarsilkmills.in"
    give_access([viewer], {"fms": "view"}, [other["id"]])
    try:
        mine = api.get("/api/fms/weak-spots", headers=H(viewer)).json()
        assert mine["systems"] == [] and [x["name"] for x in mine["departments"]] == ["Store"]
    finally:
        from app import store
        store.execute("DELETE FROM accounts WHERE email=%s", (viewer,))
