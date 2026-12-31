"""FMS panel fed by the company's system list sheet: sync, auto-detected stages, one-click accept.
Fake readers only (sample grids, sample names); nothing talks to Google."""
import asyncio
import json
from datetime import date

import pytest
import fms_fakes
from test_fms_layout import LAYOUT_A
from test_fms_skill import RULES

from app import auth, db, departments as dp, store

pytestmark = pytest.mark.db

ADMIN = "boss@bhaskarsilkmills.in"
USER = "ramesh@bhaskarsilkmills.in"
SHEET = "https://docs.google.com/spreadsheets/d/{}/edit"


def H(email):
    return {"authorization": "Bearer " + auth.make_token(email)[0]}


def c(text, *links):
    return {"text": str(text), "links": list(links)}


def row(name, dept, status, fmt, sheet="", pc="", hod="", owner="", extra=()):
    return [c(name), c(dept), c(status), c(fmt), c(pc), c(hod), c(owner),
            c("file", SHEET.format(sheet)) if sheet else c(""), *[c("x", u) for u in extra]]


HEAD = [c("System Name"), c("Department"), c("Current Status"), c("Format"), c("PC"), c("PS"), c("Owner"),
        c("System File Name"), c("Dashboard Link")]


def master_grid():
    return [
        [c("Running"), c("3")],
        HEAD,
        row("Order FMS", "Production", "Roll out", "FMS", "sheet-order-01", "Asha", "Mohan", "Ravi",
            ["https://lookerstudio.google.com/reporting/x"]),
        row("Plain Sheet FMS", "Production", "Roll out", "FMS", "sheet-plain-01"),
        row("Old FMS", "Production", "Hold", "FMS", "sheet-old-0001"),
        row("Visit Log", "Marketing + Sales", "Roll out", "Other", extra=["https://www.appsheet.com/start/x"]),
        row("Batch Costing", "", "Creation Stage", ""),
    ]


@pytest.fixture
def env(client, monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", ADMIN)
    store.init()
    dp.init()
    for t in ("dept_systems", "departments", "dept_checks", "dept_methods"):
        db.execute(f"DELETE FROM {t}")
    for t in ("dept_stage_jobs", "dept_weekly_scores"):
        db.execute(f"DELETE FROM warehouse.{t}")
    db.execute("DELETE FROM skills WHERE id LIKE 'sys-%%'")
    store.set_setting(dp.MASTER_KEY, {})
    grid = {"rows": master_grid()}
    reads = []

    async def master_reader(m):
        reads.append(m)
        if m["spreadsheet_id"] == "BADSHEET0001":
            raise ValueError("Ye file nahi mili")
        return grid["rows"]

    async def tabs(system):
        if system["spreadsheet_id"] == "sheet-order-01":
            return ["How to use", "FMS", "Rules"]
        return ["Sheet1"]

    async def reader(system):
        if system["spreadsheet_id"] == "sheet-order-01" and system.get("tab") == "Rules":
            return [list(r) for r in RULES]
        if system["spreadsheet_id"] == "sheet-order-01":
            return [list(r) for r in LAYOUT_A]
        return [["Lot", "Party"], ["L1", "Party A"]]

    monkeypatch.setattr(dp, "MASTER_READER", master_reader)
    monkeypatch.setattr(dp, "TABS", tabs)
    monkeypatch.setattr(dp, "READER", reader)
    monkeypatch.setattr(dp, "HEADS", fms_fakes.heads)
    monkeypatch.setattr(dp, "_today", lambda: date(2026, 12, 10))
    client.grid, client.reads = grid, reads
    return client


def connect(api, link=SHEET.format("master-sheet-01"), tab=""):
    return api.put("/api/fms/master", json={"link": link, "tab": tab, "source": "shared"}, headers=H(ADMIN))


def systems(api):
    data = api.get("/api/fms", headers=H(ADMIN)).json()
    return data, {s["name"]: s for d in data["departments"] for s in d["systems"]}


def test_non_admin_gets_403(env):
    for method, url in [("put", "/api/fms/master"), ("post", "/api/fms/master/sync"),
                        ("post", "/api/fms/connect-all"), ("post", "/api/fms/systems/x/accept")]:
        assert getattr(env, method)(url, json={}, headers=H(USER)).status_code == 403, url


def test_connect_fills_departments_and_systems(env):
    r = connect(env)
    assert r.status_code == 200, r.text
    assert r.json()["new"] == 5
    assert env.reads[0]["spreadsheet_id"] == "master-sheet-01" and env.reads[0]["tab"] == "System Details"
    data, s = systems(env)
    assert [d["name"] for d in data["departments"]] == ["Production", "Marketing + Sales", "No department"]
    o = s["Order FMS"]
    assert (o["pc"], o["hod"], o["owner"], o["status"], o["format"]) == ("Asha", "Mohan", "Ravi", "Roll out", "FMS")
    assert [x["kind"] for x in o["links"]] == ["Sheet", "Looker"]
    assert o["state"] == "setup_baaki" and o["spreadsheet_id"] == "sheet-order-01" and o["in_sheet"]
    assert s["Old FMS"]["state"] == "band"
    assert s["Visit Log"]["state"] == "sirf_link" and s["Visit Log"]["links"][0]["kind"] == "AppSheet"
    assert s["Batch Costing"]["state"] == "band" and s["Batch Costing"]["links"] == []
    assert data["master"]["spreadsheet_id"] == "master-sheet-01" and data["master"]["last_sync_at"]
    assert data["summary"][0] == {"department": "Production", "total": 3, "roll_out": 2, "alignment": 0,
                                  "hold": 1, "closed": 0, "none": 0}


def test_bad_link_and_read_error(env):
    assert connect(env, link="not a sheet").status_code == 400
    r = connect(env, link="BADSHEET0001")
    assert r.status_code == 200 and r.json()["ok"] is False
    data, _ = systems(env)
    assert "nahi mili" in data["master"]["last_error"]


def test_resync_updates_moves_and_marks_missing_without_deleting(env):
    connect(env)
    rows = master_grid()
    rows[2][2] = c("Hold")                       # Order FMS goes on hold
    rows[3][1] = c("QC")                         # Plain Sheet FMS moves to QC
    del rows[5]                                  # Visit Log no longer in the list
    env.grid["rows"] = rows
    r = env.post("/api/fms/master/sync", headers=H(ADMIN))
    assert r.status_code == 200 and r.json()["ok"], r.text
    data, s = systems(env)
    assert s["Order FMS"]["status"] == "Hold" and s["Order FMS"]["state"] == "band"
    assert next(d for d in data["departments"] if any(x["name"] == "Plain Sheet FMS" for x in d["systems"]))["name"] == "QC"
    assert s["Visit Log"]["in_sheet"] is False
    assert len(s) == 5


def test_autodetect_proposes_and_accept_sets_up(env):
    connect(env)
    out = asyncio.run(dp.autodetect_all())
    assert out == {"total": 2, "found": 1, "failed": 1}
    _, s = systems(env)
    p = s["Order FMS"]["proposal"]
    assert p["tab"] == "FMS" and p["source"] == "shared"
    assert [x["name"] for x in p["stages"]] == ["S1 - CRR", "S2 - Dispatch"]
    assert "No stage blocks found" in s["Plain Sheet FMS"]["proposal"]["error"]
    assert s["Old FMS"]["proposal"] is None  # on hold: not opened

    r = env.post(f"/api/fms/systems/{s['Order FMS']['id']}/accept", headers=H(ADMIN))
    assert r.status_code == 200, r.text
    _, s = systems(env)
    o = s["Order FMS"]
    assert o["state"] == "juda" and o["tab"] == "FMS" and o["skill_id"]
    assert o["health"]["check_status"] == 0 and o["health"]["rows"] == 3
    assert o["tabs"] == ["How to use", "FMS", "Rules"]
    skill = store.get_skill(o["skill_id"])
    assert "## Flow (Rules tab)" in skill["content"] and "S1 with PAYMENT ISSUE → CLOSED" in skill["content"]


def test_accept_without_proposal_is_400(env):
    connect(env)
    _, s = systems(env)
    assert env.post(f"/api/fms/systems/{s['Order FMS']['id']}/accept", headers=H(ADMIN)).status_code == 400


def scored_row(sheet, *linked):
    """Order FMS with `linked` files, and a score cell that reads `sheet`."""
    r = row("Order FMS", "Production", "Roll out", "FMS", "x")
    r[7] = c("file", *(SHEET.format(x) for x in linked))
    return [*r, {**c("-50"), "formula": f'=IMPORTRANGE("{SHEET.format(sheet)}","Data Feeder!H4")'}]


def order(api):
    return systems(api)[1]["Order FMS"]


def test_a_system_read_from_the_old_file_moves_to_the_one_the_companys_score_reads(env):
    """Connected when only the link was looked at: the link still names a closed file, so the checklist looked empty."""
    env.grid["rows"][2] = scored_row("sheet-order-01", "sheet-order-01")
    connect(env)
    asyncio.run(dp.by_itself())
    assert order(env)["state"] == "juda" and db.rows("SELECT count(*) AS n FROM warehouse.dept_stage_jobs")[0]["n"] == 4
    sid = order(env)["id"]
    old = json.dumps([{"kind": "Sheet", "url": SHEET.format("sheet-closed-61")}])
    db.execute("UPDATE dept_systems SET spreadsheet_id='sheet-closed-61', links=%s, link=%s WHERE id=%s", (old, SHEET.format("sheet-closed-61"), sid))

    asyncio.run(dp.sync_master())
    s = order(env)
    assert (s["id"], s["spreadsheet_id"], s["state"], s["link"]) == (sid, "sheet-order-01", "setup_baaki", SHEET.format("sheet-order-01"))
    assert db.rows("SELECT 1 FROM warehouse.dept_stage_jobs") == []  # the closed file's jobs are not this system's work
    assert db.rows("SELECT 1 FROM warehouse.dept_weekly_scores WHERE planned > 0") == []
    asyncio.run(dp.by_itself())
    assert order(env)["state"] == "juda" and db.rows("SELECT count(*) AS n FROM warehouse.dept_stage_jobs")[0]["n"] == 4


def test_the_sheet_a_person_chose_stays_whatever_the_list_says(env):
    env.grid["rows"][2] = scored_row("sheet-order-01", "sheet-closed-61")
    connect(env)
    asyncio.run(dp.by_itself())
    db.execute("UPDATE dept_systems SET spreadsheet_id='sheet-by-hand-1' WHERE id=%s", (order(env)["id"],))
    asyncio.run(dp.sync_master())
    assert (order(env)["spreadsheet_id"], order(env)["state"]) == ("sheet-by-hand-1", "juda")
    env.grid["rows"][2] = scored_row("sheet-next-year", "sheet-closed-61")
    asyncio.run(dp.sync_master())
    assert (order(env)["spreadsheet_id"], order(env)["state"]) == ("sheet-by-hand-1", "juda")


def test_a_new_file_in_the_score_formula_is_followed(env):
    env.grid["rows"][2] = scored_row("sheet-order-01", "sheet-order-01")
    connect(env)
    asyncio.run(dp.by_itself())
    env.grid["rows"][2] = scored_row("sheet-next-year", "sheet-order-01")
    asyncio.run(dp.sync_master())
    assert (order(env)["spreadsheet_id"], order(env)["state"]) == ("sheet-next-year", "setup_baaki")


def test_set_up_system_keeps_its_sheet_on_resync(env):
    connect(env)
    asyncio.run(dp.autodetect_all())
    _, s = systems(env)
    env.post(f"/api/fms/systems/{s['Order FMS']['id']}/accept", headers=H(ADMIN))
    rows = master_grid()
    rows[2][7] = c("file", SHEET.format("sheet-other-99"))
    env.grid["rows"] = rows
    env.post("/api/fms/master/sync", headers=H(ADMIN))
    _, s = systems(env)
    assert s["Order FMS"]["spreadsheet_id"] == "sheet-order-01" and s["Order FMS"]["state"] == "juda"
