"""The FMS dashboard: score of the period, what is happening now, where work is stuck, and whether the systems are running.
Made-up sheets and names only; nothing here talks to Google."""
import json
from datetime import date, timedelta

import pytest
from test_fms_master_sync import ADMIN, H, USER, env  # noqa: F401 - env: fixture

from app import db, departments as dp, fms_dashboard, fms_weak, store
from app.dept_score import StageJob

TODAY = date(2026, 12, 10)  # Thursday; last full week = Mon 30 Nov - Sun 6 Dec
VIEWER = "viewer@bhaskarsilkmills.in"


def ago(days):
    return TODAY - timedelta(days=days)


def job(plan, actual=None, *, system="S1", stage="S1 Cutting", doer="Ramesh", row_no=7, dept="D1"):
    return dept, StageJob(system=system, row_no=row_no, row_key=f"L{row_no}", stage=stage, doer=doer, plan=plan, actual=actual)


# ---- what waits (pure) ---------------------------------------------------------------------------

def test_late_jobs_are_split_by_how_long_they_wait():
    out = fms_weak.waiting([job(ago(d)) for d in (1, 7, 8, 30, 31, 400)] + [job(TODAY), job(ago(3), ago(1))], TODAY)
    assert out["late_now"] == 6 and out["ages"] == {"late_week": 2, "late_month": 2, "late_old": 2}


def test_the_most_stuck_come_first_and_the_longest_wait_breaks_a_tie():
    out = fms_weak.waiting([
        job(ago(2), stage="S2 Packing", doer="Asha"), job(ago(3), stage="S2 Packing", doer="asha "), job(ago(9), doer="Ramesh"),
        job(ago(5), system="S2", doer=""), job(ago(6), system="S2", doer="Asha", dept="D2")], TODAY)
    assert [(r["department"], r["system"], r["late_now"], r["days"]) for r in out["systems"]] == [
        ("D1", "S1", 3, 9), ("D2", "S2", 1, 6), ("D1", "S2", 1, 5)]
    assert [(r["system"], r["stage"], r["late_now"]) for r in out["stages"]][0] == ("S1", "S2 Packing", 2)
    assert [(r["department"], r["doer"], r["late_now"]) for r in out["doers"]] == [("D1", "Asha", 2), ("D1", "Ramesh", 1), ("D2", "Asha", 1)]
    assert out["no_doer"] == 1 and [(d, (TODAY - j.plan).days) for d, j in out["oldest"]][:2] == [("D1", 9), ("D2", 6)]


def test_the_lists_stay_short():
    out = fms_weak.waiting([job(ago(n + 1), system=f"S{n}", doer=f"Doer {n}", row_no=n) for n in range(20)], TODAY, top=5)
    assert [len(out[k]) for k in ("systems", "stages", "doers", "oldest")] == [5, 5, 5, 5] and out["late_now"] == 20


# ---- the page's numbers --------------------------------------------------------------------------

@pytest.fixture
def panel(env, monkeypatch):  # noqa: F811
    """Two departments with a connected system each, one more that nobody fills in, and four without numbers."""
    monkeypatch.setattr(dp, "_today", lambda: TODAY)
    env.d = {n: dp.add_department(n)["id"] for n in ("Production", "Store")}
    env.s = {}

    def system(name, dept, *, connected=True, **cols):
        s = dp.add_system(env.d[dept], name=name, kind="link", link="https://example.com/x", added_by=ADMIN)
        cols = {"spreadsheet_id": f"sheet-{len(env.s)}", "format": "FMS", "last_read_at": 1000.0 + len(env.s),
                **({"kind": "fms", "layout": json.dumps({"stages": [1]}), "tab": "FMS"} if connected else {}), **cols}
        db.execute(f"UPDATE dept_systems SET {', '.join(f'{k}=%s' for k in cols)} WHERE id=%s", (*cols.values(), s["id"]))
        env.s[name] = s["id"]

    system("Order FMS", "Production")
    system("Spare FMS", "Production", unparsed=3)
    system("Stock FMS", "Store", last_error="Google did not open it")
    system("New FMS", "Production", connected=False)
    system("Visit Log", "Store", connected=False, spreadsheet_id="", format="Other")
    system("Old FMS", "Store", connected=False, status="Hold")

    def add(name, plan, actual=None, stage="S1 Cutting", doer="Ramesh", n=1):
        d = db.rows("SELECT d.id, d.name FROM departments d JOIN dept_systems s ON s.department_id=d.id WHERE s.id=%s", (env.s[name],))[0]
        for i in range(n):
            db.execute("INSERT INTO warehouse.dept_stage_jobs (system_id, department_id, department, system, row_no, row_key, stage, doer, "
                       "plan_date, actual_date, tab) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'FMS')",
                       (env.s[name], d["id"], d["name"], name, 10 + i, f"L{i}", stage, doer, plan, actual))
    env.add = add
    week = date(2026, 12, 1)
    add("Order FMS", week, week, doer="Asha", n=6)                         # on time
    add("Order FMS", week, week + timedelta(days=2), n=2)                   # late
    add("Order FMS", week, None, stage="S2 Packing", n=4)                   # open, 9 days
    add("Stock FMS", week, week, doer="Mohan", n=5)
    add("Stock FMS", week, None, doer="", n=1)
    add("Order FMS", week - timedelta(days=7), None, n=1)                   # the week before: 1 open of 2
    add("Order FMS", week - timedelta(days=7), week - timedelta(days=7), n=1)
    add("Spare FMS", date(2026, 9, 1), None, n=1)                           # 100 days
    add("Spare FMS", date(2026, 9, 1), date(2027, 9, 1), n=1)               # a year typed wrong
    add("Order FMS", TODAY, None, n=2)
    add("Order FMS", TODAY, TODAY, n=1)
    add("Order FMS", TODAY + timedelta(days=3), TODAY, n=1)                 # done before its day
    add("Order FMS", TODAY - timedelta(days=2), TODAY - timedelta(days=2), n=1)
    yield env
    store.execute("DELETE FROM accounts WHERE email=%s", (VIEWER,))


def board(api, who=ADMIN, **params):
    r = api.get("/api/fms/dashboard", params=params, headers=H(who))
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.db
def test_the_score_is_the_other_tabs_score_with_the_change_and_the_trend(panel):
    out = board(panel)
    t = out["total"]
    assert (out["start"], out["end"], out["weeks"]) == ("2026-11-30", "2026-12-06", 1)
    assert (t["planned"], t["done"], t["done_on_time"], t["late"], t["pending"], t["score_pct"]) == (18, 13, 11, 2, 5, -33.33)
    same = dp.by_system(1)["total"]
    assert all(t[k] == same[k] for k in same if k != "worst")
    assert t["before"] == -50.0 and t["change"] == 16.67
    assert [w["week"] for w in out["trend"]][-2:] == ["2026-11-23", "2026-11-30"] and len(out["trend"]) == 8
    assert [w["score_pct"] for w in out["trend"]][-3:] == [None, -50.0, -33.33]
    assert out["trend"][-1]["planned"] == 18 and out["trend"][-1]["pending"] == 5


@pytest.mark.db
def test_longer_periods_compare_with_as_many_weeks_before(panel):
    panel.add("Order FMS", date(2026, 10, 27), None, n=1)  # in the four weeks before the last four
    out = board(panel, weeks=4)
    assert out["start"] == "2026-11-09" and out["total"]["planned"] == 20 and out["total"]["before"] == -100.0
    assert out["total"]["score_pct"] == dp.by_system(4)["total"]["score_pct"]
    assert board(panel, weeks=8)["total"]["before"] == -75.0  # 1 September: one open, one done late


@pytest.mark.db
def test_what_is_happening_now(panel):
    now = board(panel)["now"]
    assert now["due_today"] == {"planned": 3, "open": 2} and now["done_today"] == 2
    assert now["this_week"] == {"start": "2026-12-07", "planned": 4, "done": 2}  # up to today; what is planned later is not due
    assert now["late_now"] == 7 and now["ages"] == {"late_week": 0, "late_month": 6, "late_old": 1}


@pytest.mark.db
def test_where_work_is_stuck_names_people_and_systems(panel):
    s = board(panel)["stuck"]
    assert [(r["system"], r["department"], r["late_now"], r["days"]) for r in s["systems"]] == [
        ("Order FMS", "Production", 5, 16), ("Spare FMS", "Production", 1, 100), ("Stock FMS", "Store", 1, 9)]
    assert (s["stages"][0]["system"], s["stages"][0]["stage"], s["stages"][0]["late_now"]) == ("Order FMS", "S2 Packing", 4)
    assert [(r["doer"], r["late_now"]) for r in s["doers"]] == [("Ramesh", 6)] and s["no_doer"] == 1
    first = s["oldest"][0]
    assert (first["system"], first["department"], first["stage"], first["doer"], first["days"], first["row_no"]) == (
        "Spare FMS", "Production", "S1 Cutting", "Ramesh", 100, 10)
    assert first["link"].endswith("/sheet-1/edit") and first["department_id"] == panel.d["Production"]


@pytest.mark.db
def test_departments_side_by_side_and_one_department_shows_its_systems(panel):
    rows = board(panel)["rows"]
    assert [(r["name"], r["score_pct"], r["before"], r["late_now"], r["systems"]) for r in rows] == [
        ("Production", -41.67, -50.0, 6, 2), ("Store", -16.67, None, 1, 1)]
    out = board(panel, department=panel.d["Production"])
    assert out["department"] == panel.d["Production"] and [d["name"] for d in out["departments"]] == ["Production", "Store"]
    assert [(r["name"], r["system_id"], r["score_pct"], r["late_now"]) for r in out["rows"]] == [
        ("Order FMS", panel.s["Order FMS"], -41.67, 5), ("Spare FMS", panel.s["Spare FMS"], None, 1)]
    assert out["total"]["planned"] == 12 and out["now"]["late_now"] == 6 and "Stock FMS" not in json.dumps(out)


@pytest.mark.db
def test_who_does_well_and_who_does_not(panel):
    p = board(panel)["people"]
    assert [(r["system"], r["score_pct"]) for r in p["low_systems"]] == [("Order FMS", -41.67), ("Stock FMS", -16.67)]
    assert [(r["doer"], r["score_pct"]) for r in p["low_doers"]] == [("Ramesh", -83.33)]
    assert [(r["doer"], r["department"], r["score_pct"]) for r in p["best_doers"]] == [("Asha", "Production", 0.0), ("Mohan", "Store", 0.0)]


@pytest.mark.db
def test_whether_the_systems_are_running(panel):
    h = board(panel)["health"]
    assert h["total"] == 5 and h["states"] == {"juda": 2, "setup_baaki": 1, "login_gaya": 0, "sheet_nahi_khuli": 1,
                                                "layout_badla": 0, "sirf_link": 1}
    assert [(p["system"], p["state"]) for p in h["problems"]] == [
        ("Stock FMS", "sheet_nahi_khuli"), ("New FMS", "setup_baaki"), ("Spare FMS", "dates")]
    assert "Google did not open it" in h["problems"][0]["why"] and "3 dates" in h["problems"][2]["why"]
    # The wrong year is no work done; Order and Stock FMS had some in the last 14 days.
    assert [(q["system"], q["last_done"], q["late_now"]) for q in h["quiet"]] == [("Spare FMS", None, 1)]
    assert h["quiet_days"] == fms_dashboard.QUIET_DAYS == 14 and h["last_read_at"] == 1002.0


@pytest.mark.db
def test_a_quiet_system_says_when_it_was_last_used(panel):
    panel.add("Spare FMS", date(2026, 10, 1), date(2026, 10, 5))
    assert board(panel)["health"]["quiet"][0]["last_done"] == "2026-10-05"
    panel.add("Spare FMS", date(2026, 10, 1), TODAY - timedelta(days=13))
    assert board(panel)["health"]["quiet"] == []


@pytest.mark.db
def test_only_own_departments(panel):
    from conftest import give_access
    assert panel.get("/api/fms/dashboard", headers=H(USER)).status_code == 403
    assert panel.get("/api/fms/dashboard", params={"weeks": 12}, headers=H(ADMIN)).status_code == 400
    give_access([VIEWER], {"fms": "view"}, [panel.d["Store"]])
    out = board(panel, VIEWER)
    assert [d["name"] for d in out["departments"]] == ["Store"] and out["total"]["planned"] == 6
    assert "Order FMS" not in json.dumps(out) and "Production" not in json.dumps(out)
    # One department only: its systems, not a table with one line.
    assert [r["name"] for r in out["rows"]] == ["Stock FMS"] and out["department"] == panel.d["Store"]
    for url in ("/api/fms/dashboard", "/api/fms/jobs?what=late"):
        assert panel.get(url, params={"department": panel.d["Production"], "what": "late"}, headers=H(VIEWER)).status_code == 404


@pytest.mark.db
def test_nothing_connected_yet(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(dp, "_today", lambda: TODAY)
    out = board(env)
    assert out["departments"] == [] and out["total"]["score_pct"] is None and out["total"]["change"] is None and out["rows"] == []
    assert out["health"]["total"] == 0 and out["health"]["last_read_at"] is None and out["now"]["late_now"] == 0


# ---- the jobs behind a count ---------------------------------------------------------------------

def listed(api, what, who=ADMIN, **params):
    r = api.get("/api/fms/jobs", params={"what": what, **params}, headers=H(who))
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.db
def test_every_count_opens_exactly_its_jobs(panel):
    now = board(panel)["now"]
    assert len(listed(panel, "late")) == now["late_now"] and listed(panel, "late")[0]["delay_days"] == 100
    assert {k: len(listed(panel, k)) for k in now["ages"]} == now["ages"]
    assert len(listed(panel, "due_today")) == now["due_today"]["open"] and len(listed(panel, "done_today")) == now["done_today"]
    assert len(listed(panel, "late", department=panel.d["Store"])) == 1
    assert panel.get("/api/fms/jobs", params={"what": "all"}, headers=H(ADMIN)).status_code == 400


@pytest.mark.db
def test_a_very_long_list_is_cut_and_own_departments_only(panel, monkeypatch):
    from conftest import give_access
    monkeypatch.setattr(fms_dashboard, "MAX_JOBS", 3)
    assert [j["delay_days"] for j in listed(panel, "late")] == [100, 16, 9]
    give_access([VIEWER], {"fms": "view"}, [panel.d["Store"]])
    assert {j["system"] for j in listed(panel, "late", VIEWER)} == {"Stock FMS"}
