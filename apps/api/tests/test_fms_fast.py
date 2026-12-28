"""The FMS panel stays quick: sheets are read beside the requests, only what changed is written, and a tab loads only the
jobs it needs. Made-up sheets and names only."""
import asyncio
import random
import threading
import time
from datetime import date, datetime, timedelta

import pytest
from test_departments import ADMIN, TODAY, WEEK, add_fms, roll, run, sheets  # noqa: F401 - sheets: fixture
from test_fms_layout import LAYOUT_A, LAYOUT_B

from app import db, departments as dp, dept_score as ds, fms_layout, fms_weak

pytestmark = pytest.mark.db


def saved(system_id):
    return db.rows("SELECT row_no, stage, doer, plan_date, actual_date, department_id, xmin::text AS written "
                   "FROM warehouse.dept_stage_jobs WHERE system_id=%s ORDER BY row_no, stage", (system_id,))


# ---- everybody else is served meanwhile ------------------------------------------------------------

async def longest_stop(work):
    """The longest time the server's main line stood still while `work` ran."""
    gaps, last = [0.0], time.perf_counter()

    async def tick():
        nonlocal last
        while True:
            await asyncio.sleep(0.005)
            now = time.perf_counter()
            gaps.append(now - last)
            last = now
    t = asyncio.create_task(tick())
    await asyncio.sleep(0.02)
    await work
    await asyncio.sleep(0.02)
    t.cancel()
    return max(gaps)


def slow(monkeypatch, module, name):
    real = getattr(module, name)

    def slowly(*args, **kwargs):
        time.sleep(0.6)
        return real(*args, **kwargs)
    monkeypatch.setattr(module, name, slowly)


@pytest.mark.parametrize("module, name", [(fms_layout, "extract"), (dp, "_write_jobs"), (dp, "recompute")])
def test_reading_the_sheets_keeps_nobody_waiting(sheets, monkeypatch, module, name):  # noqa: F811
    d = dp.add_department("Production")
    s = add_fms(d["id"], "SA", "Order FMS")
    slow(monkeypatch, module, name)
    assert run(longest_stop(dp.refresh_all())) < 0.4
    assert len(saved(s["id"])) == 4 and roll(d["id"])["score_pct"] == -62.5


def test_looking_for_stages_keeps_nobody_waiting(sheets, monkeypatch):  # noqa: F811
    d = dp.add_department("Production")
    s = dp.add_system(d["id"], name="New FMS", kind="link", link="https://docs.google.com/spreadsheets/d/SA/edit", added_by=ADMIN)
    db.execute("UPDATE dept_systems SET spreadsheet_id='SA', format='FMS' WHERE id=%s", (s["id"],))

    async def tabs(system):
        return ["FMS"]

    async def heads(system, tabs, raw=True):
        return {"FMS": LAYOUT_A}
    monkeypatch.setattr(dp, "TABS", tabs)
    monkeypatch.setattr(dp, "HEADS", heads)
    slow(monkeypatch, fms_layout, "detect")
    assert run(longest_stop(dp.propose(s["id"]))) < 0.4
    assert dp.db.rows("SELECT proposal FROM dept_systems WHERE id=%s", (s["id"],))[0]["proposal"]


def test_the_system_list_keeps_nobody_waiting(sheets, monkeypatch):  # noqa: F811
    async def read(m):
        return []
    monkeypatch.setattr(dp, "MASTER_READER", read)
    monkeypatch.setattr(dp, "master", lambda: {"spreadsheet_id": "M", "added_by": ADMIN})
    monkeypatch.setattr(dp, "_save_master", lambda values: None)
    monkeypatch.setattr(dp.fms_master, "read", lambda grid: {"systems": [], "header_row": 1, "skipped": []})
    slow(monkeypatch, dp, "_apply_master")
    assert run(longest_stop(dp.sync_master())) < 0.4


# ---- only what changed is written ------------------------------------------------------------------

def test_an_unchanged_sheet_is_not_written_again(sheets):  # noqa: F811
    d = dp.add_department("Production")
    s = add_fms(d["id"], "SA", "Order FMS")
    run(dp.refresh_all())
    before = saved(s["id"])
    run(dp.refresh_all())
    assert saved(s["id"]) == before  # "written" too: the same rows, not new ones
    db.execute("DELETE FROM warehouse.dept_stage_jobs WHERE system_id=%s AND row_no=7", (s["id"],))
    run(dp.refresh_all())
    assert [{**r, "written": ""} for r in saved(s["id"])] == [{**r, "written": ""} for r in before]  # a lost row comes back


def test_a_changed_sheet_is(sheets):  # noqa: F811
    d = dp.add_department("Production")
    s = add_fms(d["id"], "SB", "Spare FMS")
    run(dp.refresh_all())
    assert roll(d["id"])["done"] == 1
    grid = [list(r) for r in LAYOUT_B]
    grid[7][6] = "05/12/2026"
    sheets["SB"] = grid
    run(dp.refresh_all())
    assert sum(1 for j in saved(s["id"]) if j["actual_date"]) == 2 and roll(d["id"])["done"] == 2


def test_a_department_is_scored_once_after_its_last_sheet(sheets, monkeypatch):  # noqa: F811
    a, b = dp.add_department("Production"), dp.add_department("Store")
    add_fms(a["id"], "SA", "Order FMS")
    add_fms(b["id"], "SB", "Spare FMS")
    add_fms(a["id"], "SB", "Extra FMS")
    scored, real = [], dp.recompute
    monkeypatch.setattr(dp, "recompute", lambda dept_id: (scored.append(dept_id), real(dept_id)))
    monkeypatch.setattr(dp, "_now", lambda: datetime(2026, 12, 10, 11, 0))  # Thursday: early in a week last week is locked too, with one more scoring
    run(dp.refresh_all())
    assert sorted(scored) == sorted([a["id"], b["id"]])
    assert (roll(a["id"])["planned"], roll(b["id"])["planned"]) == (6, 2)


# ---- side by side, and still right -----------------------------------------------------------------

def test_two_reads_of_a_sheet_at_the_same_time_count_each_job_once(sheets):  # noqa: F811
    d = dp.add_department("Production")
    s = dp._system(add_fms(d["id"], "SA", "Order FMS")["id"])
    lists = [[ds.StageJob("Order FMS", r, str(r), f"S{k}", "Asha", WEEK, None) for r in range(300)] for k in range(6)]
    for _ in range(4):
        start = threading.Barrier(len(lists))

        def write(jobs):
            start.wait()
            dp._write_jobs(s, jobs)
        threads = [threading.Thread(target=write, args=(x,)) for x in lists]
        [t.start() for t in threads]
        [t.join() for t in threads]
        assert len(saved(s["id"])) == 300 and len({j["stage"] for j in saved(s["id"])}) == 1


def test_two_scorings_at_the_same_time_keep_one_score(sheets):  # noqa: F811
    d = dp.add_department("Production")
    add_fms(d["id"], "SA", "Order FMS")
    run(dp.refresh_all())
    want = db.rows("SELECT COUNT(*) AS n FROM warehouse.dept_weekly_scores")[0]["n"]
    for _ in range(4):
        start = threading.Barrier(6)
        threads = [threading.Thread(target=lambda: (start.wait(), dp.recompute(d["id"]))) for _ in range(6)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        assert db.rows("SELECT COUNT(*) AS n FROM warehouse.dept_weekly_scores")[0]["n"] == want


@pytest.mark.parametrize("change", ["closed", "removed", "set up again", "department removed"])
def test_a_system_changed_while_its_sheet_was_read_gets_nothing_from_the_old_read(sheets, monkeypatch, change):  # noqa: F811
    d = dp.add_department("Production")
    s = add_fms(d["id"], "SA", "Order FMS")

    async def reader(system):
        if change == "closed":
            db.execute("UPDATE dept_systems SET status='Hold' WHERE id=%s", (s["id"],))
        elif change == "removed":
            dp.remove_system(s["id"])
        elif change == "department removed":
            dp.delete_department(d["id"])
        else:
            db.execute("UPDATE dept_systems SET spreadsheet_id='SB' WHERE id=%s", (s["id"],))
        return LAYOUT_A
    monkeypatch.setattr(dp, "READER", reader)
    out = run(dp.refresh_all())
    assert out[s["id"]]["ok"] is True and saved(s["id"]) == []


def test_a_system_removed_before_its_turn_does_not_stop_the_others(sheets, monkeypatch):  # noqa: F811
    d = dp.add_department("Production")
    a, b, c = (add_fms(d["id"], sid, name) for sid, name in (("SA", "Order FMS"), ("SB", "Spare FMS"), ("SB", "Extra FMS")))

    async def reader(system):
        if system["id"] == a["id"]:
            dp.remove_system(b["id"])
        return LAYOUT_A if system["spreadsheet_id"] == "SA" else LAYOUT_B
    monkeypatch.setattr(dp, "READER", reader)
    assert set(run(dp.refresh_all())) == {a["id"], c["id"]}
    assert roll(d["id"])["planned"] == 6


def test_a_system_moved_while_its_sheet_was_read_counts_in_its_new_department(sheets, monkeypatch):  # noqa: F811
    a, b = dp.add_department("Production"), dp.add_department("Store")
    s = add_fms(a["id"], "SA", "Order FMS")
    moved = []

    async def reader(system):
        if not moved:
            moved.append(1)
            db.execute("UPDATE dept_systems SET department_id=%s WHERE id=%s", (b["id"], s["id"]))
        return LAYOUT_A
    monkeypatch.setattr(dp, "READER", reader)
    run(dp.refresh_all())
    assert {j["department_id"] for j in saved(s["id"])} <= {b["id"]}
    run(dp.refresh_all())
    assert {j["department_id"] for j in saved(s["id"])} == {b["id"]} and roll(b["id"])["planned"] == 4


def test_the_system_list_does_not_undo_a_setup_made_meanwhile(sheets, monkeypatch):  # noqa: F811
    d = dp.add_department("Production")
    s = dp.add_system(d["id"], name="Order FMS", kind="link", link="https://docs.google.com/spreadsheets/d/SA/edit", added_by=ADMIN)
    item = {"department": "Production", "name": "Order FMS", "links": [{"kind": "Sheet", "url": "https://docs.google.com/spreadsheets/d/SA/edit"}],
            "status": "Roll out", "format": "FMS", "pc": "", "hod": "", "owner": "", "spreadsheet_id": "SA"}
    real = db.rows

    def rows(query, params=None):
        out = real(query, params)
        if "lower(name)=lower" in query and out:  # the list was just read; an admin sets the system up with another sheet
            db.execute("UPDATE dept_systems SET kind='fms', layout='{\"stages\": [1]}', spreadsheet_id='SB', link='mine', "
                       "proposal='found' WHERE id=%s", (s["id"],))
        return out
    monkeypatch.setattr(db, "rows", rows)
    dp._apply_master([item], ADMIN)
    now = real("SELECT spreadsheet_id, link, proposal, status FROM dept_systems WHERE id=%s", (s["id"],))[0]
    assert (now["spreadsheet_id"], now["link"], now["proposal"]) == ("SB", "mine", "found")


# ---- a tab loads only the jobs it needs ------------------------------------------------------------

@pytest.fixture
def history(sheets):  # noqa: F811
    """Two years of jobs in two departments."""
    a, b = dp.add_department("Production"), dp.add_department("Store")
    systems = [add_fms(a["id"], "SA", "Order FMS"), add_fms(a["id"], "SB", "Spare FMS"), add_fms(b["id"], "SB", "Store FMS")]
    pick = random.Random(7)
    rows = []
    for i in range(1500):
        s = systems[i % 3]
        plan = TODAY + timedelta(days=pick.randint(-700, 30))
        actual = None if pick.random() < 0.2 else plan + timedelta(days=pick.choice([0, 0, -1, 3, 20]))
        rows.append((s["id"], b["id"] if i % 3 == 2 else a["id"], "Store" if i % 3 == 2 else "Production", s["name"], i, f"L{i}",
                     f"S{i % 4}", pick.choice(["Asha", "ramesh", "Ramesh ", "Kiran", ""]), plan, actual))
    with db.connection() as con, con.cursor() as cur:
        cur.executemany("INSERT INTO warehouse.dept_stage_jobs VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", rows)
    return [a["id"], b["id"]], [(r[1], ds.StageJob(r[0], *r[4:])) for r in rows]


def test_only_the_jobs_of_the_period_and_the_open_old_ones_are_loaded(history):
    depts, every = history
    _, start, end = dp.period(4, None, TODAY)
    got = [j for _, j in dp._stage_pairs(depts, start, end, TODAY)]
    want = [j for _, j in every if start <= j.plan <= end or (j.actual is None and j.plan < TODAY)]
    assert len(got) == len(want) < len(every) / 2 and set(got) == set(want)


@pytest.mark.parametrize("weeks", [1, 4, 8])
def test_every_tab_gives_the_numbers_of_all_jobs(history, weeks):
    depts, every = history
    _, start, end = dp.period(weeks, None, TODAY)
    got = dp.by_system(weeks, today=TODAY)
    for s in got["systems"]:
        want = fms_weak.side([j for _, j in every if j.system == s["system_id"]], start, end, TODAY)
        assert {k: s[k] for k in want} == want
    assert got["total"]["planned"] == sum(1 for _, j in every if start <= j.plan <= end)
    doers, want = dp.by_doer(weeks, today=TODAY), fms_weak.by_doer(every, start, end, TODAY)
    for kind in ("doers", "few"):
        assert [(d["department_id"], ds.normal_doer(d["doer"]), d["planned"], d["score_pct"], d["late_now"], d["avg_delay"]) for d in doers[kind]] \
            == [(d["department"], ds.normal_doer(d["doer"]), d["planned"], d["score_pct"], d["late_now"], d["avg_delay"]) for d in want[kind]]
    weak, want = dp.weak_spots(weeks, today=TODAY), fms_weak.breakdown(every, start, end, TODAY)
    assert [(s["system_id"], s["planned"], s["score_pct"], s["late_now"]) for s in weak["systems"]] \
        == [(s["system"], s["planned"], s["score_pct"], s["late_now"]) for s in want["systems"]]
    one = dp.period_scores(depts, weeks, today=TODAY, doer="Ramesh")
    his = [j for _, j in every if ds.normal_doer(j.doer) == "ramesh"]
    assert one["score"] == ds.score_range(his, start, end) and one["late_now"] == len(ds.late_now(his, TODAY))


def test_the_weekly_scores_are_those_of_all_jobs(history):
    depts, every = history
    dp.recompute(depts[0])
    mine = [j for d, j in every if d == depts[0]]
    for week in dp._weeks(TODAY):
        want = ds.score(mine, week)
        got = roll(depts[0], week)
        assert {k: got[k] for k in want} == want
        asha = ds.score([j for j in mine if j.doer == "Asha"], week)
        if asha["planned"]:
            assert roll(depts[0], week, doer="Asha")["score_pct"] == asha["score_pct"]


def test_the_list_behind_a_number_is_complete(history):
    depts, every = history
    mine = [j for d, j in every if d == depts[0]]
    _, start, end = dp.period(4, None, TODAY)
    sid = mine[0].system
    assert len(dp.jobs(depts[0], sid, week=start, weeks=4)) == sum(1 for j in mine if j.system == sid and start <= j.plan <= end)
    assert len(dp.jobs(depts[0], late=True)) == sum(1 for j in mine if j.actual is None and j.plan < TODAY)
    assert len(dp.jobs(depts[0], doer="RAMESH")) == sum(1 for j in mine if ds.normal_doer(j.doer) == "ramesh")
    assert len(dp.jobs(depts[0], stage="S1", week=date(2026, 11, 30), late=True)) == sum(
        1 for j in mine if j.stage == "S1" and WEEK <= j.plan <= WEEK + timedelta(days=6) and j.actual is None and j.plan < TODAY)
