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
    out = fms_weak.waiting([job(ago(n + 1), system=f"S{n}", doer=f"Doer {n}", row_no=n) for n in range(20)], TODAY, top=5, oldest=10)
    assert [len(out[k]) for k in ("systems", "stages", "doers", "oldest")] == [5, 5, 5, 10] and out["late_now"] == 20


def test_the_most_delayed_are_the_period_jobs_done_longest_after_their_plan():
    jobs = [job(ago(9), ago(7), row_no=1), job(ago(9), ago(2), row_no=2), job(ago(9), ago(9), row_no=3), job(ago(9), None, row_no=4),
            job(ago(40), ago(1), row_no=5)]
    assert [(j.row_no, (j.actual - j.plan).days) for _, j in fms_weak.most_delayed(jobs, ago(10), ago(4), 10)] == [(2, 7), (1, 2)]
    assert len(fms_weak.most_delayed(jobs, ago(10), ago(4), 1)) == 1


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
                **({"kind": "fms", "layout": json.dumps({"stages": [{"name": "S1 Cutting"}, {"name": "S2 Packing"}]}), "tab": "FMS"} if connected else {}), **cols}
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
def test_work_done_after_the_last_day_counts_as_pending_everywhere_on_the_page(panel):
    """The company's own score does the same: for 30 Nov - 6 Dec, a job done on 8 December was not done."""
    panel.add("Order FMS", date(2026, 12, 4), date(2026, 12, 8))
    panel.add("Order FMS", date(2026, 11, 27), date(2026, 12, 2))  # the week before, done in this one
    out = board(panel)
    t = out["total"]
    assert (t["planned"], t["done"], t["late"], t["pending"], t["minus"], t["late_now"]) == (19, 13, 2, 6, 8, 7)
    assert t["before"] == -66.67 and t["score_pct"] == dp.by_system(1)["total"]["score_pct"] == -36.84
    assert [(w["planned"], w["done"], w["pending"], w["score_pct"]) for w in out["trend"]][-2:] == [(3, 1, 2, -66.67), (19, 13, 6, -36.84)]
    counts = {"done": 13, "delayed": 2, "pending": 6, "minus": 8, "on_time": 11, "late": 7}
    assert {k: len(listed(panel, k, weeks=1)) for k in counts} == counts
    assert "2026-12-08" in {j["actual"] for j in listed(panel, "pending", weeks=1)}
    both = board(panel, start="2026-11-27", end="2026-12-08")["total"]  # days that hold both dates: two more done late
    assert (both["planned"], both["late"]) == (21, 4)


@pytest.mark.db
def test_longer_periods_compare_with_as_many_weeks_before(panel):
    panel.add("Order FMS", date(2026, 10, 27), None, n=1)  # in the four weeks before the last four
    out = board(panel, weeks=4)
    assert out["start"] == "2026-11-09" and out["total"]["planned"] == 20 and out["total"]["before"] == -100.0
    assert out["total"]["score_pct"] == dp.by_system(4)["total"]["score_pct"]
    assert board(panel, weeks=8)["total"]["before"] == -100.0  # 1 September: one open, one with the wrong year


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


@pytest.mark.db
def test_the_ten_tasks_stuck_longest_and_the_ten_done_latest(panel):
    t = board(panel)["tasks"]
    first = t["stuck"][0]
    assert (first["system"], first["department"], first["stage"], first["doer"], first["days"], first["row_no"], first["actual"]) == (
        "Spare FMS", "Production", "S1 Cutting", "Ramesh", 100, 10, None)
    assert first["link"].endswith("/sheet-1/edit") and first["department_id"] == panel.d["Production"]
    assert len(t["stuck"]) == 7 and [(d["system"], d["days"], d["actual"]) for d in t["delayed"]] == [("Order FMS", 2, "2026-12-03")] * 2
    panel.add("Stock FMS", date(2026, 12, 2), None, doer="Mohan", n=20)
    assert len(board(panel)["tasks"]["stuck"]) == 10


# ---- from all departments down to one doer --------------------------------------------------------

NUMBERS = ("planned", "done", "done_on_time", "late", "pending", "late_now", "score_pct")


def numbers(row):
    return tuple(row[k] for k in NUMBERS)


@pytest.mark.db
def test_the_departments_with_all_their_numbers(panel):
    out = board(panel)
    assert out["level"] == "all" and list(out["tables"]) == ["departments", "doers"]
    assert [(r["name"], *numbers(r), r["before"], r["systems"]) for r in out["tables"]["departments"]] == [
        ("Production", 12, 8, 6, 2, 4, 6, -41.67, -50.0, 2), ("Store", 6, 5, 5, 0, 1, 1, -16.67, None, 1)]


@pytest.mark.db
def test_a_department_opens_all_its_systems_and_its_doers(panel):
    out = board(panel, department=panel.d["Production"])
    assert (out["level"], out["department"], out["names"]["department"]) == ("department", panel.d["Production"], "Production")
    assert [d["name"] for d in out["departments"]] == ["Production", "Store"] and list(out["tables"]) == ["systems", "doers"]
    assert [(r["name"], r["system_id"], *numbers(r)) for r in out["tables"]["systems"]] == [
        ("Order FMS", panel.s["Order FMS"], 12, 8, 6, 2, 4, 5, -41.67), ("Spare FMS", panel.s["Spare FMS"], 0, 0, 0, 0, 0, 1, None)]
    assert [(r["name"], *numbers(r)) for r in out["tables"]["doers"]] == [("Ramesh", 6, 2, 0, 2, 4, 6, -83.33), ("Asha", 6, 6, 6, 0, 0, 0, 0.0)]
    assert numbers(out["total"]) == (12, 8, 6, 2, 4, 6, -41.67) and out["now"]["late_now"] == 6
    assert "Stock FMS" not in json.dumps(out) and {t["department"] for t in out["tasks"]["stuck"]} == {"Production"}


@pytest.mark.db
def test_a_system_opens_its_doers_and_stages(panel):
    out = board(panel, system=panel.s["Order FMS"])
    assert (out["level"], out["department"], out["system"]) == ("system", panel.d["Production"], panel.s["Order FMS"])
    assert out["names"] == {"department": "Production", "system": "Order FMS", "doer": ""} and list(out["tables"]) == ["doers", "stages"]
    assert [(r["name"], *numbers(r)) for r in out["tables"]["doers"]] == [("Ramesh", 6, 2, 0, 2, 4, 5, -83.33), ("Asha", 6, 6, 6, 0, 0, 0, 0.0)]
    assert [(r["name"], r["planned"], r["late_now"]) for r in out["tables"]["stages"]] == [("S2 Packing", 4, 4), ("S1 Cutting", 8, 1)]
    assert numbers(out["total"]) == (12, 8, 6, 2, 4, 5, -41.67) and out["total"]["before"] == -50.0
    assert len(out["tasks"]["stuck"]) == 5 and "Spare FMS" not in json.dumps(out)
    assert out["sheet"]["link"].endswith("/sheet-0/edit") and out["sheet"]["last_read_at"] == 1000.0
    assert [r["doer"] for r in out["people"]["low_doers"]] == ["Ramesh"]


@pytest.mark.db
def test_jobs_without_a_doer_are_a_line_of_their_own_that_opens_nobody(panel):
    rows = board(panel, system=panel.s["Stock FMS"])["tables"]["doers"]
    assert [(r["name"], r["doer"], r["planned"], r["score_pct"]) for r in rows] == [("No doer name", "", 1, -100.0), ("Mohan", "Mohan", 5, 0.0)]


@pytest.mark.db
def test_a_doer_opens_everything_about_them(panel):
    panel.add("Spare FMS", date(2026, 12, 1), date(2026, 12, 1), doer=" ramesh ", n=1)  # the same person, typed otherwise
    out = board(panel, department=panel.d["Production"], doer="Ramesh")
    assert (out["level"], out["doer"], out["names"]["doer"]) == ("doer", "Ramesh", "Ramesh")
    assert numbers(out["total"]) == (7, 3, 1, 2, 4, 6, -71.43) and out["total"]["before"] == -50.0
    assert [(r["name"], *numbers(r)) for r in out["tables"]["systems"]] == [
        ("Order FMS", 6, 2, 0, 2, 4, 5, -83.33), ("Spare FMS", 1, 1, 1, 0, 0, 1, 0.0)]
    assert list(out["tables"]) == ["systems", "stages"] and out["trend"][-1]["planned"] == 7
    assert out["now"]["due_today"] == {"planned": 3, "open": 2} and {t["doer"].casefold() for t in out["tasks"]["stuck"]} == {"ramesh"}
    assert "Asha" not in json.dumps(out)


@pytest.mark.db
def test_a_department_or_system_that_is_gone_is_said_so(panel):
    for url in ("/api/fms/dashboard", "/api/fms/jobs"):
        for q in ({"department": "gone"}, {"system": "gone"}, {"department": panel.d["Store"], "system": panel.s["Order FMS"]}):
            assert panel.get(url, params={**q, "what": "late"}, headers=H(ADMIN)).status_code == 404, (url, q)


@pytest.mark.db
def test_a_doer_needs_a_department_and_the_wrong_name_is_no_error(panel):
    assert panel.get("/api/fms/dashboard", params={"doer": "Ramesh"}, headers=H(ADMIN)).status_code == 400
    out = board(panel, department=panel.d["Store"], doer="Ramesh")
    assert out["total"]["planned"] == 0 and out["tables"]["systems"] == []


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
    assert out["level"] == "department" and [r["name"] for r in out["tables"]["systems"]] == ["Stock FMS"] and out["department"] == panel.d["Store"]
    for url in ("/api/fms/dashboard", "/api/fms/jobs?what=late"):
        for q in ({"department": panel.d["Production"]}, {"system": panel.s["Order FMS"]},
                  {"department": panel.d["Store"], "system": panel.s["Order FMS"]}, {"department": panel.d["Production"], "doer": "Ramesh"}):
            assert panel.get(url, params={**q, "what": "late"}, headers=H(VIEWER)).status_code == 404, (url, q)


@pytest.mark.db
def test_nothing_connected_yet(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(dp, "_today", lambda: TODAY)
    out = board(env)
    assert out["departments"] == [] and out["total"]["score_pct"] is None and out["total"]["change"] is None and out["tables"]["departments"] == []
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
    for scope in ({}, {"department": panel.d["Production"]}, {"system": panel.s["Order FMS"]}, {"department": panel.d["Production"], "doer": "Ramesh"},
                  {"system": panel.s["Order FMS"], "stage": "S2 Packing"}):
        t = board(panel, **{k: v for k, v in scope.items() if k != "stage"})
        t = t["total"] if "stage" not in scope else next(r for r in t["tables"]["stages"] if r["name"] == scope["stage"])
        got = {k: len(listed(panel, w, weeks=1, **scope)) for k, w in (("planned", "planned"), ("done", "done"), ("done_on_time", "on_time"),
                                                                       ("late", "delayed"), ("pending", "pending"), ("late_now", "late"))}
        assert got == {k: t[k] for k in got}, scope
    assert panel.get("/api/fms/jobs", params={"what": "all"}, headers=H(ADMIN)).status_code == 400


@pytest.mark.db
def test_a_very_long_list_is_cut_and_own_departments_only(panel, monkeypatch):
    from conftest import give_access
    monkeypatch.setattr(fms_dashboard, "MAX_JOBS", 3)
    assert [j["delay_days"] for j in listed(panel, "late")] == [100, 16, 9]
    give_access([VIEWER], {"fms": "view"}, [panel.d["Store"]])
    assert {j["system"] for j in listed(panel, "late", VIEWER)} == {"Stock FMS"}


# ---- dates picked by hand, and who works at each stage -------------------------------------------------

@pytest.mark.db
def test_dates_picked_by_hand_give_the_same_numbers_as_the_week_they_cover(panel):
    out, week = board(panel, start="2026-11-30", end="2026-12-06"), board(panel)
    assert (out["start"], out["end"], out["weeks"]) == ("2026-11-30", "2026-12-06", 0)
    assert all(out[k] == week[k] for k in ("total", "tables", "trend", "people", "now", "tasks"))


@pytest.mark.db
def test_any_first_and_last_day_compared_with_as_many_days_before(panel):
    out = board(panel, start="2026-12-02", end="2026-12-10")  # Wednesday to today
    assert (out["total"]["planned"], out["total"]["done"], out["total"]["pending"]) == (4, 2, 2)
    assert out["total"]["before"] == -40.0  # 23 Nov - 1 Dec: 20 planned, 12 on time; the two done on 3 December were not done yet
    assert out["trend"][-1]["week"] == "2026-11-30"  # the last full week in it
    assert board(panel, start="2026-12-01", end="2026-12-01")["total"]["planned"] == 18
    late = board(panel, start="2026-10-01", end="2026-10-07")
    assert late["total"]["planned"] == 0 and late["total"]["late_now"] == 7 and late["trend"][-1]["week"] == "2026-09-28"


@pytest.mark.db
def test_a_count_of_picked_dates_opens_exactly_its_jobs(panel):
    dates = {"start": "2026-11-24", "end": "2026-12-01"}
    t = board(panel, **dates)["total"]
    assert t["planned"] == 20
    got = {k: len(listed(panel, w, **dates)) for k, w in (("planned", "planned"), ("done_on_time", "on_time"), ("late", "delayed"), ("pending", "pending"))}
    assert got == {k: t[k] for k in got}


@pytest.mark.db
def test_dates_that_make_no_period_are_refused(panel):
    for q in ({"start": "2026-12-06", "end": "2026-11-30"}, {"start": "2026-12-01"}, {"end": "2026-12-01"},
              {"start": "2026-12-01", "end": "2026-12-11"}, {"start": "2025-01-01", "end": "2026-12-01"}):
        for url in ("/api/fms/dashboard", "/api/fms/jobs"):
            assert panel.get(url, params={**q, "what": "planned"}, headers=H(ADMIN)).status_code == 400, (url, q)


@pytest.mark.db
def test_a_system_says_who_works_at_each_stage_in_the_order_of_its_sheet(panel):
    panel.add("Order FMS", date(2026, 12, 2), None, doer="", n=1)
    out = board(panel, system=panel.s["Order FMS"])
    stages = sorted(out["tables"]["stages"], key=lambda r: r["no"])
    assert [(r["name"], r["no"]) for r in stages] == [("S1 Cutting", 1), ("S2 Packing", 2)]
    assert [[(d["name"], *numbers(d)) for d in r["doers"]] for r in stages] == [
        [("No doer name", 1, 0, 0, 0, 1, 1, -100.0), ("Ramesh", 2, 2, 0, 2, 0, 1, -50.0), ("Asha", 6, 6, 6, 0, 0, 0, 0.0)],
        [("Ramesh", 4, 0, 0, 0, 4, 4, -100.0)]]
    for r in stages:
        assert all(sum(d[k] for d in r["doers"]) == r[k] for k in NUMBERS[:-1])
    one = listed(panel, "pending", system=panel.s["Order FMS"], stage="S2 Packing", doer="Ramesh", department=panel.d["Production"])
    assert len(one) == 4
    assert "doers" not in board(panel, department=panel.d["Production"], doer="Ramesh")["tables"]["stages"][0]


# ---- doer by doer: the score, and which systems it was lost in ----------------------------------------

@pytest.mark.db
def test_every_doer_of_every_department_with_one_score(panel):
    panel.add("Stock FMS", date(2026, 12, 1), None, doer="asha", n=1)  # another department's Asha is a line of her own
    rows = board(panel)["tables"]["doers"]
    assert [(r["name"], r["department"], r["planned"], r["score_pct"]) for r in rows] == [
        ("No doer name", "Store", 1, -100.0), ("asha", "Store", 1, -100.0), ("Ramesh", "Production", 6, -83.33),
        ("Asha", "Production", 6, 0.0), ("Mohan", "Store", 5, 0.0)]
    for r in rows[1:]:  # the line is what the doer's own box says
        assert numbers(board(panel, department=r["department_id"], doer=r["doer"])["total"]) == numbers(r)


@pytest.mark.db
def test_a_doer_s_systems_say_how_many_tasks_cost_the_score_and_how_much(panel):
    panel.add("Spare FMS", date(2026, 12, 1), date(2026, 12, 4), n=2)
    dept = {"department": panel.d["Production"], "doer": "Ramesh"}
    out = board(panel, **dept)
    rows = {r["name"]: r for r in out["tables"]["systems"]}
    # 8 planned: in Order FMS 4 pending and 2 delayed cost 5 of them, in Spare FMS 2 delayed cost 1.
    assert {n: (r["minus"], r["minus_points"]) for n, r in rows.items()} == {"Order FMS": (6, -62.5), "Spare FMS": (2, -12.5)}
    assert out["total"]["score_pct"] == -75.0 and out["total"]["minus"] == 8
    assert len(listed(panel, "minus", **dept)) == 8 and len(listed(panel, "minus", system=panel.s["Spare FMS"], **dept)) == 2
    one = board(panel, system=panel.s["Order FMS"], **dept)
    assert one["level"] == "doer" and [(r["name"], r["no"], r["minus"]) for r in one["tables"]["stages"]] == [("S2 Packing", 2, 4), ("S1 Cutting", 1, 2)]


@pytest.mark.db
def test_a_system_that_cost_nothing_or_had_nothing_planned(panel):
    rows = board(panel, department=panel.d["Production"], doer="Asha")["tables"]["systems"]
    assert [(r["minus"], r["minus_points"]) for r in rows] == [(0, 0.0)]
    rows = {r["name"]: r for r in board(panel, department=panel.d["Production"], doer="Ramesh")["tables"]["systems"]}
    assert (rows["Spare FMS"]["planned"], rows["Spare FMS"]["minus"], rows["Spare FMS"]["minus_points"]) == (0, 0, None)
