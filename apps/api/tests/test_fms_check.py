"""FMS panel: checking BSM AI's counts against a doer's company scoring sheet (made-up sheets and names)."""
import asyncio
from datetime import date

import pytest
from test_fms_layout import LAYOUT_A

from app import auth, db, departments as dp, fms_check, fms_layout, store

ADMIN = "boss@bhaskarsilkmills.in"
USER = "ramesh@bhaskarsilkmills.in"
HEADER = ["Sr", "System", "Total TODAY Activities (Planned)", "TOTAL Activities done (Actual)",
          "Activities Late Done", "Activities done -On time", "PENDING ACTIVITES", "SCORING"]


def task_count(order_row=(3, 2, 1, 1, 1, -50), dates=("01/12/2026", "15/12/2026")):
    return [
        ["From", dates[0], "To", dates[1]],
        [],
        HEADER,
        [1, "Order FMS", *order_row],
        [2, "Spare FMS", "#REF!", "#REF!", "#REF!", "#REF!", "#REF!", "#REF!"],
        [3, "Dispatch FMS", 2, 2, 0, 2, 0, 0],
        [4, "Dispatch FMS", 2, 2, 0, 2, 0, 0],
        [5, "Unknown FMS", 1, 1, 0, 1, 0, 0],
    ]


def serial(d):
    return (d - date(1899, 12, 30)).days


def test_read_scoring_labels_and_dates():
    got = fms_check.read_scoring(task_count())
    assert (got["date_from"], got["date_to"]) == (date(2026, 12, 1), date(2026, 12, 15))
    first = got["rows"][0]
    assert first == {"row": 4, "name": "Order FMS", "planned": 3, "actual": 2, "late": 1, "on_time": 1, "pending": 1,
                     "scoring": -50.0, "flag": ""}
    serials = fms_check.read_scoring(task_count(dates=(serial(date(2026, 12, 1)), serial(date(2026, 12, 15)))))
    assert (serials["date_from"], serials["date_to"]) == (date(2026, 12, 1), date(2026, 12, 15))
    messy = task_count()
    messy[2] = [h.upper().replace(" ", "  ") for h in HEADER]
    assert fms_check.read_scoring(messy)["rows"][0]["late"] == 1


def test_ref_and_twice_flagged():
    rows = {(r["name"], r["row"]): r["flag"] for r in fms_check.read_scoring(task_count())["rows"]}
    assert rows[("Spare FMS", 5)] == "ref"
    assert rows[("Dispatch FMS", 6)] == rows[("Dispatch FMS", 7)] == "twice"
    assert rows[("Unknown FMS", 8)] == ""


def test_from_after_to_error():
    with pytest.raises(ValueError, match="The From date is after the To date"):
        fms_check.read_scoring(task_count(dates=("15/12/2026", "01/12/2026")))


def test_missing_column_error():
    grid = task_count()
    grid[2] = HEADER[:4] + ["Something"] + HEADER[5:]
    with pytest.raises(ValueError, match="Column not found"):
        fms_check.read_scoring(grid)


@pytest.fixture(scope="module", autouse=True)
def _close_pool():
    yield
    db.close()


@pytest.fixture
def setup(monkeypatch):
    store.init()
    dp.init()
    for t in ("dept_systems", "departments", "dept_checks", "dept_methods", "dept_doer_alias"):
        db.execute(f"DELETE FROM {t}")
    for t in ("dept_stage_jobs", "dept_weekly_scores"):
        db.execute(f"DELETE FROM warehouse.{t}")
    grids = {"SA": LAYOUT_A, "TC": task_count()}

    async def reader(system):
        return [list(r) for r in grids[system["spreadsheet_id"]]]

    monkeypatch.setattr(dp, "READER", reader)

    monkeypatch.setattr(dp, "TABS", _no_tabs)
    d = dp.add_department("Production")
    s = dp.add_system(d["id"], name="Order FMS", kind="fms", spreadsheet_id="SA",
                      layout=fms_layout.detect(LAYOUT_A), added_by=ADMIN)
    asyncio.run(dp.refresh_system(s["id"]))
    return {"grids": grids, "system": s}


def check(doer="CRM team"):
    return asyncio.run(dp.run_check(sheet_id="TC", source="shared", tab="Task Count", doer=doer, email=ADMIN))


@pytest.mark.db
def test_check_matches_when_counts_equal(setup):
    out = check()
    order = next(r for r in out["rows"] if r["name"] == "Order FMS")
    assert order["system_id"] == setup["system"]["id"]
    assert order["ours"] == {"planned": 3, "actual": 2, "late": 1, "on_time": 1, "pending": 1, "score_pct": -50.0}
    assert order["match"] is True
    assert dp.last_checks()[setup["system"]["id"]]["match"] is True


@pytest.mark.db
def test_a_doers_sheet_counts_work_done_after_its_last_day_as_late(setup):
    """Its daily rows ask only whether Actual is after the Plan date, unlike a system's own score tab."""
    setup["grids"]["SA"] = [list(r) for r in LAYOUT_A]
    setup["grids"]["SA"][8][5] = "18/12/2026"  # the open job, done three days after the sheet's To date
    asyncio.run(dp.refresh_system(setup["system"]["id"]))
    setup["grids"]["TC"] = task_count(order_row=(3, 3, 2, 1, 0, -33.33))
    order = next(r for r in check()["rows"] if r["name"] == "Order FMS")
    assert order["match"] is True and order["ours"]["score_pct"] == -33.33


@pytest.mark.db
def test_check_mismatch_when_one_count_differs(setup):
    setup["grids"]["TC"] = task_count(order_row=(6, 4, 2, 2, 2, -50))  # same score, other counts
    order = next(r for r in check()["rows"] if r["name"] == "Order FMS")
    assert order["ours"]["score_pct"] == order["sheet"]["scoring"] == -50.0
    assert order["match"] is False
    assert dp.last_checks()[setup["system"]["id"]]["match"] is False


@pytest.mark.db
def test_unknown_system_row_not_compared(setup):
    rows = {r["name"]: r for r in check()["rows"]}
    assert rows["Unknown FMS"]["system_id"] is None and rows["Unknown FMS"]["match"] is None
    assert rows["Spare FMS"]["match"] is None and rows["Spare FMS"]["flag"] == "ref"


@pytest.mark.db
def test_doer_alias_remembered(setup):
    check("CRM team")
    again = check("")
    assert again["doer"] == "CRM team"
    assert next(r for r in again["rows"] if r["name"] == "Order FMS")["match"] is True


@pytest.mark.db
def test_check_needs_doer_first_time(setup):
    with pytest.raises(ValueError, match="doer"):
        check("")


@pytest.mark.db
def test_check_jobs_for_a_cell(setup):
    got = dp.check_jobs(setup["system"]["id"], "CRM team", date(2026, 12, 1), date(2026, 12, 15))
    assert len(got) == 3 and {j["doer"] for j in got} == {"CRM team"}


@pytest.mark.db
def test_check_route_admin_only(client, monkeypatch, setup):
    monkeypatch.setenv("ADMIN_EMAILS", ADMIN)

    def h(e):
        return {"authorization": "Bearer " + auth.make_token(e)[0]}

    body = {"sheet_id": "TC", "source": "shared", "tab": "Task Count", "doer": "CRM team"}
    assert client.post("/api/fms/check", json=body, headers=h(USER)).status_code == 403
    r = client.post("/api/fms/check", json=body, headers=h(ADMIN))
    assert r.status_code == 200 and r.json()["date_from"] == "2026-12-01"
    sid = setup["system"]["id"]
    url = f"/api/fms/check/{sid}/jobs?doer=CRM%20team&date_from=2026-12-01&date_to=2026-12-15"
    assert client.get(url, headers=h(USER)).status_code == 403
    assert len(client.get(url, headers=h(ADMIN)).json()) == 3


@pytest.mark.db
def test_system_not_set_up_is_not_compared(setup):
    db.execute("UPDATE dept_systems SET status='Hold' WHERE id=%s", (setup["system"]["id"],))
    order = next(r for r in check()["rows"] if r["name"] == "Order FMS")
    assert order["system_id"] == setup["system"]["id"]
    assert order["match"] is None and order["flag"] == "setup"


async def _no_tabs(system):
    """No tab list in tests that do not need it: the skill is drafted without a Rules flow."""
    raise LookupError("no tabs in this test")
