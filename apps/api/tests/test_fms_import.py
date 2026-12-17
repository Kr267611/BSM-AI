"""FMS panel: importing the department-wise system list (made-up sheet ids and names only)."""
import json

import pytest
from test_fms_layout import LAYOUT_A

from app import auth, db, departments as dp, fms_import, fms_layout

ADMIN = "boss@bhaskarsilkmills.in"
USER = "ramesh@bhaskarsilkmills.in"
LINK = "https://docs.google.com/spreadsheets/d/SHEET1abcdefghijklmnopqrst/edit#gid=0"

CSV = f"""Department,System,Format,Link,Status
Production,Order FMS,FMS,{LINK},Roll out
Production,Printing Looker,Other,https://lookerstudio.google.com/reporting/abc,Roll out
QC,QC Checklist,Checklist,https://docs.google.com/spreadsheets/d/SHEET2abcdefghijklmnopqrst/edit,Hold
"""


def test_parse_csv_and_tsv():
    rows = fms_import.parse(CSV)
    assert len(rows) == 3
    assert rows[0] == {"department": "Production", "system": "Order FMS", "format": "FMS", "link": LINK,
                       "status": "Roll out"}
    tsv = "department\tsystem\tformat\tlink\tstatus\n\nQC\tQC Checklist\tChecklist\t\tHold\n"
    assert fms_import.parse(tsv) == [{"department": "QC", "system": "QC Checklist", "format": "Checklist",
                                      "link": "", "status": "Hold"}]


def test_parse_needs_header():
    with pytest.raises(ValueError):
        fms_import.parse("Production,Order FMS,FMS\n")


def test_sheet_id_from_link():
    assert fms_import.sheet_id(LINK) == "SHEET1abcdefghijklmnopqrst"
    assert fms_import.sheet_id("https://lookerstudio.google.com/reporting/abc") == ""
    assert fms_import.sheet_id("") == ""


@pytest.fixture
def clean():
    dp.init()
    for t in ("dept_systems", "departments"):
        db.execute(f"DELETE FROM {t}")
    for t in ("dept_stage_jobs", "dept_weekly_scores"):
        db.execute(f"DELETE FROM warehouse.{t}")


@pytest.mark.db
def test_import_creates_and_updates(clean):
    out = dp.import_systems(fms_import.parse(CSV), ADMIN)
    assert (out["new"], out["updated"], out["skipped"]) == (3, 0, [])
    systems = {s["name"]: s for s in db.rows("SELECT * FROM dept_systems")}
    assert {d["name"] for d in dp.list_departments()} == {"Production", "QC"}
    order = systems["Order FMS"]
    assert (order["kind"], order["spreadsheet_id"], order["status"], order["format"]) == \
        ("link", "SHEET1abcdefghijklmnopqrst", "Roll out", "FMS")
    assert systems["Printing Looker"]["spreadsheet_id"] == ""
    assert systems["QC Checklist"]["status"] == "Hold"
    # a set-up system keeps its layout on re-import
    db.execute("UPDATE dept_systems SET kind='fms', layout=%s WHERE id=%s",
               (json.dumps(fms_layout.detect(LAYOUT_A)), order["id"]))
    again = dp.import_systems(fms_import.parse(CSV.replace("Hold", "Roll out").replace("Production,", "production,")),
                              ADMIN)
    assert (again["new"], again["updated"]) == (0, 3)
    assert db.rows("SELECT COUNT(*) AS n FROM dept_systems")[0]["n"] == 3
    assert len(dp.list_departments()) == 2
    after = {s["name"]: s for s in db.rows("SELECT * FROM dept_systems")}
    assert after["Order FMS"]["kind"] == "fms" and after["Order FMS"]["layout"]
    assert after["QC Checklist"]["status"] == "Roll out"


@pytest.mark.db
def test_import_skips_rows_without_system(clean):
    out = dp.import_systems([{"department": "QC", "system": " ", "format": "", "link": "", "status": ""},
                             {"department": "", "system": "Loose FMS", "format": "", "link": "", "status": ""}], ADMIN)
    assert out["new"] == 0
    assert out["skipped"] == [{"row": 2, "reason": "System ka naam nahi"},
                              {"row": 3, "reason": "Department ka naam nahi"}]


@pytest.mark.db
def test_import_route_admin_only(client, monkeypatch, clean):
    monkeypatch.setenv("ADMIN_EMAILS", ADMIN)

    def h(e):
        return {"authorization": "Bearer " + auth.make_token(e)[0]}

    assert client.post("/api/fms/import", json={"text": CSV}, headers=h(USER)).status_code == 403
    r = client.post("/api/fms/import", json={"text": CSV}, headers=h(ADMIN))
    assert r.status_code == 200 and r.json()["new"] == 3
    assert client.post("/api/fms/import", json={"text": "a,b\n"}, headers=h(ADMIN)).status_code == 400
