"""Every doer in one list, best to weakest. Made-up names only; nothing here talks to Google."""
import asyncio
import json
from datetime import date, timedelta

import pytest
from test_fms_by_system import END, START, TODAY, bot, day, job, many  # noqa: F401 - bot, many: fixtures
from test_fms_master_sync import ADMIN, H, USER, c, env  # noqa: F401 - fixtures

from app import db, departments as dp, fms_chat, fms_weak
from app.errors import ToolInputError


def work(doer, *, on_time=0, late=0, open_=0, dept="D1", system="S1"):
    """Jobs planned on 1 December: done that day, done 2 days later, or still open."""
    actual = [day(1)] * on_time + [day(3)] * late + [None] * open_
    return [(dept, job(day(1), a, doer=doer, system=system, row_no=7 + i)) for i, a in enumerate(actual)]


def ranked(*groups):
    return fms_weak.by_doer([j for g in groups for j in g], START, END, TODAY)


# ---- the list ------------------------------------------------------------------------------------

def test_best_score_first_and_more_work_wins_a_tie():
    out = ranked(work("Asha", on_time=5), work("Ramesh", on_time=3, late=2), work("Suresh", on_time=9), work("Mohan", open_=6))
    assert [(d["doer"], d["score_pct"]) for d in out["doers"]] == [("Suresh", 0.0), ("Asha", 0.0), ("Ramesh", -20.0), ("Mohan", -100.0)]
    ramesh = out["doers"][2]
    assert (ramesh["planned"], ramesh["done"], ramesh["late"], ramesh["pending"], ramesh["avg_delay"]) == (5, 5, 2, 0, 2.0)
    assert out["few"] == [] and out["no_name"] == {}


def test_too_few_jobs_are_listed_apart_never_as_the_best():
    old = [("D1", job(date(2026, 9, 1), doer="Gopal"))]
    idle = [("D1", job(date(2026, 9, 1), date(2026, 9, 1), doer="Idle"))]
    out = ranked(work("Asha", on_time=5), work("Lucky", on_time=1), old, idle)
    assert [d["doer"] for d in out["doers"]] == ["Asha"]
    assert [(d["doer"], d["planned"], d["late_now"]) for d in out["few"]] == [("Lucky", 1, 0), ("Gopal", 0, 1)]


def test_one_name_in_a_department_is_one_doer_and_in_two_departments_two():
    out = ranked(work("Ramesh", on_time=3), work(" RAMESH ", on_time=3), work("Ramesh", open_=5, dept="D2"))
    assert [(d["doer"], d["department"], d["planned"]) for d in out["doers"]] == [("Ramesh", "D1", 6), ("Ramesh", "D2", 5)]


def test_a_doers_systems_weakest_first_and_the_longest_wait_names_its_system():
    out = ranked(work("Asha", on_time=4), work("Asha", open_=2, system="S2"),
                 [("D1", job(date(2026, 9, 1), doer="Asha", system="S3", stage="S9 Billing", row_no=3))])
    asha, = out["doers"]
    assert [(s["system"], s["planned"], s["score_pct"], s["late_now"]) for s in asha["systems"]] == [
        ("S2", 2, -100.0, 2), ("S1", 4, 0.0, 0), ("S3", 0, None, 1)]
    assert (asha["worst"]["system"], asha["worst"]["stage"], asha["worst"]["days"], asha["late_now"]) == ("S3", "S9 Billing", 100, 3)


def test_jobs_without_a_name_are_counted_not_ranked():
    out = ranked(work("  ", on_time=7), work("Asha", on_time=5), [("D1", job(date(2026, 9, 1), doer=""))])
    assert [d["doer"] for d in out["doers"]] == ["Asha"] and out["few"] == [] and out["no_name"] == {"D1": 7}


# ---- the page and the bot ------------------------------------------------------------------------

@pytest.fixture
def staff(many):  # noqa: F811
    """Order FMS (Production) connected, its jobs replaced by three doers', and one doer in Store."""
    asyncio.run(dp.connect_all())
    ids = {d["name"]: d["id"] for d in dp.list_departments()}
    sid = db.rows("SELECT id FROM dept_systems WHERE name='Order FMS'")[0]["id"]
    db.execute("DELETE FROM warehouse.dept_stage_jobs")
    for dept, jobs in (("Production", work("Asha", on_time=6) + work("Ramesh", on_time=2, late=2, open_=2) + work("Lucky", on_time=1)
                        + work("", on_time=1)), ("Store", work("Kiran", open_=5))):
        for i, (_, j) in enumerate(jobs):
            db.execute("INSERT INTO warehouse.dept_stage_jobs VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                       (sid, ids[dept], dept, "Order FMS", i + 7, "k", j.stage, j.doer, j.plan, j.actual))
    many.ids = ids
    return many


@pytest.mark.db
def test_the_page_gets_names_grades_and_the_period(staff):
    r = staff.get("/api/fms/by-doer", params={"weeks": 1}, headers=H(ADMIN))
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["start"], out["end"], out["min_jobs"]) == ("2026-11-30", "2026-12-06", 5)
    assert [(d["doer"], d["department"], d["score_pct"], d["grade"][0]) for d in out["doers"]] == [
        ("Asha", "Production", 0.0, "green"), ("Ramesh", "Production", -50.0, "red"), ("Kiran", "Store", -100.0, "red")]
    ramesh = out["doers"][1]
    assert ramesh["department_id"] == staff.ids["Production"] and ramesh["systems"][0]["system"] == "Order FMS"
    assert ramesh["systems"][0]["system_id"] == ramesh["worst"]["system_id"] and ramesh["worst"]["system"] == "Order FMS"
    assert [d["doer"] for d in out["few"]] == ["Lucky"] and out["no_name"] == {staff.ids["Production"]: 1}
    assert staff.get("/api/fms/by-doer", headers=H(ADMIN)).json()["weeks"] == 4  # a week is short to judge a person
    assert staff.get("/api/fms/by-doer", params={"weeks": 12}, headers=H(ADMIN)).status_code == 400


@pytest.mark.db
def test_only_the_doers_of_ones_own_departments(staff):
    from conftest import give_access
    from app import store
    assert staff.get("/api/fms/by-doer", headers=H(USER)).status_code == 403
    viewer = "viewer@bhaskarsilkmills.in"
    give_access([viewer], {"fms": "view"}, [staff.ids["Store"]])
    try:
        out = staff.get("/api/fms/by-doer", headers=H(viewer)).json()
        assert [d["doer"] for d in out["doers"]] == ["Kiran"] and out["few"] == [] and out["no_name"] == {}
        assert [d["name"] for d in out["departments"]] == ["Store"]
    finally:
        store.execute("DELETE FROM accounts WHERE email=%s", (viewer,))


@pytest.mark.db
def test_the_bot_gives_the_same_list_shortened(staff, bot, monkeypatch):  # noqa: F811
    out = fms_chat.fms_scores({"show": "doers", "weeks": 1})
    assert [(d["doer"], d["score_pct"]) for d in out["doers"]] == [("Asha", 0.0), ("Ramesh", -50.0)]  # Production only
    assert out["doers"][1]["weakest_system"] == "Order FMS" and out["doers_in_all"] == 2 and "Kiran" not in json.dumps(out)
    assert out["too_few_jobs"] == [{"doer": "Lucky", "department": "Production", "planned": 1, "late_now": 0}]
    assert out["jobs_without_a_name"] == 1 and "_id" not in json.dumps(out)
    assert fms_chat.fms_scores({"show": "doers"})["weeks"] == 4
    monkeypatch.setattr(fms_chat, "MAX_DOERS", 1)
    short = fms_chat.fms_scores({"show": "doers", "weeks": 1})
    assert [d["doer"] for d in short["doers"]] == ["Asha", "Ramesh"] and "left_out_in_the_middle" not in short
    for i in range(4):
        db.execute("INSERT INTO warehouse.dept_stage_jobs SELECT system_id, department_id, department, system, row_no, row_key, "
                   "stage, %s, plan_date, actual_date FROM warehouse.dept_stage_jobs WHERE doer='Asha'", (f"Extra {i}",))
    short = fms_chat.fms_scores({"show": "doers", "weeks": 1})
    assert [d["doer"] for d in short["doers"]] == ["Asha", "Ramesh"] and short["left_out_in_the_middle"] == 4
    with pytest.raises(ToolInputError):
        fms_chat.fms_scores({"show": "doers", "department": "Store"})
