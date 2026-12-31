"""Every FMS system side by side (planned, done, score, delay), connecting all sure sheets in one go, and the sheets of
systems that are not scored. Made-up sheets and names only; nothing here talks to Google."""
import asyncio
import json
from datetime import date, timedelta

import pytest
import fms_fakes
from test_fms_layout import LAYOUT_A
from test_fms_master_sync import ADMIN, H, HEAD, SHEET, USER, c, connect, env, row, systems  # noqa: F401 - env: fixture

from app import access, db, departments as dp, fms_chat, fms_dashboard, fms_weak
from app.access import Person
from app.dept_score import StageJob
from app.errors import ToolInputError

# The same stages with other jobs: last year's list.
LAST_YEAR = [*LAYOUT_A[:6], *([c.replace("/2026", "/2025").replace("Party ", "Buyer ").replace("L", "K") if isinstance(c, str) else c - 365
                               for c in r] for r in LAYOUT_A[6:])]
START, END, TODAY = date(2026, 11, 30), date(2026, 12, 6), date(2026, 12, 10)


def job(plan, actual=None, *, system="S1", stage="S1 Cutting", doer="Ramesh", row_no=7):
    return StageJob(system=system, row_no=row_no, row_key=str(row_no), stage=stage, doer=doer, plan=plan, actual=actual)


def day(n):
    return date(2026, 12, n)


# ---- the numbers ---------------------------------------------------------------------------------

def test_delay_counts_only_jobs_behind_their_plan():
    s = fms_weak.side(
        [job(day(1), day(1)), job(day(1), day(4)), job(day(3), row_no=9), job(day(6), day(2))], START, END, TODAY)
    assert (s["planned"], s["done"], s["late"], s["pending"]) == (4, 3, 1, 1)
    assert (s["delayed"], s["avg_delay"]) == (2, 5.0)  # 3 days (done late) and 7 days (still open)
    assert s["late_now"] == 1 and (s["worst"]["row_no"], s["worst"]["days"]) == (9, 7)


def test_an_open_job_is_not_delayed_before_its_plan_date_has_passed():
    s = fms_weak.side([job(TODAY), job(TODAY + timedelta(days=1))], TODAY, TODAY + timedelta(days=6), TODAY)
    assert (s["planned"], s["pending"], s["delayed"], s["avg_delay"], s["late_now"], s["worst"]) == (2, 2, 0, None, 0, None)


def test_the_longest_wait_is_found_in_any_week():
    s = fms_weak.side([job(date(2026, 9, 1), row_no=3, stage="S2 Packing", doer="Asha"), job(day(2), day(2))], START, END, TODAY)
    assert s["planned"] == 1 and s["delayed"] == 0 and s["score_pct"] == 0.0
    assert s["worst"] == {"stage": "S2 Packing", "doer": "Asha", "row_no": 3, "row_key": "3", "tab": "", "plan": "2026-09-01", "days": 100}


def test_average_delay_is_rounded_to_one_place():
    s = fms_weak.side([job(day(1), day(2)), job(day(1), day(2)), job(day(1), day(3))], START, END, TODAY)
    assert s["avg_delay"] == 1.3


# ---- which sheets are sure -----------------------------------------------------------------------

def system(sid="A", sheet="sheet-a", *, layout="", tab="", name=None, **found):
    p = {"tab": "FMS", "jobs": 200, "unparsed": 0, "left_out": [], "also": [], "layout": {"stages": [1]}}
    p = {"error": found["error"]} if "error" in found else {**p, **found}
    return {"id": sid, "name": name or f"System {sid}", "spreadsheet_id": sheet, "layout": layout, "tab": tab,
            "status": dp.ROLL_OUT, "kind": "fms" if layout else "link", "proposal": "" if layout else json.dumps(p)}


def why(*all_systems, sid="A"):
    return dp.to_check(list(all_systems))[sid]


def test_a_clear_sheet_has_nothing_to_check():
    assert why(system()) == [] and why(system(unparsed=40)) == []  # the dashboard names the cells that are not dates
    assert why(system(left_out=["S2 - Dispatch"])) == []  # it can't be scored without an Actual column; the rest can


@pytest.mark.parametrize("found, text", [
    ({"jobs": 0}, "nothing is planned in it yet"), ({"unparsed": 41}, "41 Plan / Actual cells are not dates"),
    ({"ask": ["the only tab with stages is Score"]}, "the only tab with stages is Score"),
])
def test_what_a_person_should_look_at(found, text):
    reasons = why(system(**found))
    assert len(reasons) == 1 and text in reasons[0]


def test_the_same_tab_never_counts_for_two_systems():
    connected = system("B", layout="{}", tab="FMS", name="Order FMS")
    assert "already counted in Order FMS" in why(system("A"), connected)[0]
    first, second = system("A"), system("C")
    assert why(first, second) == [] and "System A" in why(first, second, sid="C")[0]
    assert why(system("A"), {**connected, "tab": "Stock"}) == []  # another tab of that sheet
    assert why(system("A"), {**connected, "status": "Hold"}) == []  # not scored


def test_only_systems_with_stages_found_are_judged():
    assert dp.to_check([system(error="The sheet did not open."), {**system("Z"), "proposal": ""}]) == {}


# ---- connecting them -----------------------------------------------------------------------------

@pytest.fixture
def many(env, monkeypatch):  # noqa: F811
    """A clear FMS, one where nothing is planned yet, one without stages, one that does not open, and two that are no FMS."""
    env.grid["rows"] = [HEAD,
        row("Order FMS", "Production", "Roll out", "FMS", "sheet-order-01"),
        row("New FMS", "Production", "Roll out", "FMS", "sheet-new-0001"),
        row("Plain Sheet FMS", "Production", "Roll out", "FMS", "sheet-plain-01"),
        row("Closed FMS", "Store", "Roll out", "FMS", "sheet-closed-01"),
        row("Old FMS", "Store", "Hold", "FMS", "sheet-old-0001"),
        row("Score File", "Production", "Roll out", "Other", "sheet-score-01",
            extra=["https://lookerstudio.google.com/reporting/x", SHEET.format("sheet-score-02")]),
        row("Visit Log", "Store", "Roll out", "Other", extra=["https://www.appsheet.com/start/x"])]
    books = {"sheet-order-01": {"FMS": LAYOUT_A}, "sheet-new-0001": {"FMS": LAYOUT_A[:6]},
             "sheet-plain-01": {"Sheet1": [["Lot", "Party"], ["L1", "Party A"]]},
             "sheet-score-01": {"Summary": [["Doer", "Marks"], ["Asha", "12"]]},
             "sheet-score-02": {"Rules": [["Stage", "Marks"], ["S1", "3"]]}}

    def book(s):
        if s["spreadsheet_id"] not in books:
            raise ToolInputError("no access")
        return books[s["spreadsheet_id"]]

    async def tabs(s):
        return list(book(s))

    async def reader(s):
        return [list(r) for r in book(s)[s["tab"]]]

    async def shown(s):
        return [[str(v) for v in r] for r in book(s)[s["tab"]]]

    for name, fn in (("TABS", tabs), ("READER", reader), ("SHOWN", shown), ("HEADS", fms_fakes.heads)):
        monkeypatch.setattr(dp, name, fn)
    connect(env)
    env.books = books
    return env


@pytest.mark.db
def test_connect_all_takes_the_sure_ones_and_leaves_the_rest_with_a_reason(many):
    assert asyncio.run(dp.connect_all()) == {"total": 1, "connected": 1, "failed": 0}
    data, s = systems(many)
    assert {n: x["state"] for n, x in s.items()} == {
        "Order FMS": "juda", "New FMS": "setup_baaki", "Plain Sheet FMS": "setup_baaki", "Closed FMS": "setup_baaki",
        "Old FMS": "band", "Score File": "sirf_link", "Visit Log": "sirf_link"}
    assert "nothing is planned" in s["New FMS"]["proposal"]["to_check"][0]
    assert s["Order FMS"]["skill_id"] and data["autodetect"]["running"] is False and data["autodetect"]["connected"] == 1
    assert asyncio.run(dp.connect_sure())["total"] == 0  # nothing sure is left


@pytest.mark.db
def test_a_sheet_that_stops_opening_does_not_stop_the_others(many, monkeypatch):
    many.books["sheet-new-0001"]["FMS"] = LAYOUT_A
    asyncio.run(dp.autodetect_all())
    db.execute("UPDATE dept_systems SET proposal=replace(proposal, '\"FMS\"', '\"FMS b\"') WHERE name='New FMS'")
    many.books.pop("sheet-order-01")
    many.books["sheet-new-0001"]["FMS b"] = LAYOUT_A
    assert asyncio.run(dp.connect_sure()) == {"total": 2, "connected": 1, "failed": 1}
    _, s = systems(many)
    assert (s["Order FMS"]["state"], s["New FMS"]["state"]) == ("sheet_nahi_khuli", "juda")


@pytest.mark.db
def test_the_button_starts_it_and_only_for_those_who_edit_every_department(many, monkeypatch):
    done = []

    async def fake():
        done.append(1)
        dp.AUTODETECT["running"] = False

    monkeypatch.setattr(dp, "connect_all", fake)
    assert many.post("/api/fms/connect-all", headers=H(USER)).status_code == 403
    r = many.post("/api/fms/connect-all", headers=H(ADMIN))
    assert r.status_code == 200 and r.json()["running"] is True
    many.get("/api/fms", headers=H(ADMIN))
    assert done == [1]


@pytest.mark.db
@pytest.mark.parametrize("reader", ["HEADS", "READER"])
def test_google_asking_to_slow_down_is_waited_out_not_taken_for_a_closed_sheet(many, monkeypatch, reader):
    """Google allows about 60 reads a minute; connecting every sheet passes that."""
    real, waits, busy = getattr(dp, reader), [], {"left": 2}

    async def limited(*args, **kw):
        if busy["left"]:
            busy["left"] -= 1
            raise ToolInputError("Google ne mana kiya (429): Quota exceeded for quota metric 'Read requests'.")
        return await real(*args, **kw)

    async def wait(seconds):
        waits.append(seconds)

    monkeypatch.setattr(dp, reader, limited)
    monkeypatch.setattr(dp.asyncio, "sleep", wait)
    assert asyncio.run(dp.connect_all()) == {"total": 1, "connected": 1, "failed": 0}
    assert waits == [dp.GOOGLE_WAIT] * 2 and systems(many)[1]["Order FMS"]["state"] == "juda"


@pytest.mark.db
def test_the_wait_for_google_ends_and_a_closed_sheet_is_not_waited_for(many, monkeypatch):
    waits = []

    async def busy(s):
        raise ToolInputError("Google Drive returned an error (429). Please try again shortly.")

    async def wait(seconds):
        waits.append(seconds)

    monkeypatch.setattr(dp.asyncio, "sleep", wait)
    asyncio.run(dp.autodetect_all())
    assert waits == []
    monkeypatch.setattr(dp, "TABS", busy)
    asyncio.run(dp.autodetect_all())
    assert len(waits) == dp.GOOGLE_TRIES * 4  # the four systems that need setup
    assert "busy" in {w["system"]: w["why"] for w in dp.by_system()["without"]}["Order FMS"]


# ---- side by side --------------------------------------------------------------------------------

@pytest.mark.db
def test_by_system_gives_numbers_and_names_those_without(many):
    asyncio.run(dp.connect_all())
    r = many.get("/api/fms/by-system", params={"weeks": 1}, headers=H(ADMIN))
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["start"], out["end"]) == ("2026-11-30", "2026-12-06")
    o, = out["systems"]
    assert (o["system"], o["department"], o["planned"], o["done"], o["late"], o["pending"], o["score_pct"]) == (
        "Order FMS", "Production", 4, 2, 1, 2, -62.5)
    assert (o["late_now"], o["delayed"], o["avg_delay"], o["grade"][0], o["last_error"]) == (2, 3, 4.0, "red", "")
    assert (o["worst"]["stage"], o["worst"]["doer"], o["worst"]["days"], o["worst"]["row_no"]) == ("S2 - Dispatch", "Store Team", 6, 7)
    assert out["total"]["planned"] == 4 and out["total"]["score_pct"] == -62.5 and out["total"]["worst"]["system"] == "Order FMS"
    assert [(d["name"], d["total"]["planned"]) for d in out["departments"]] == [("Production", 4), ("Store", 0)]
    left = {w["system"]: w["why"] for w in out["without"]}
    assert set(left) == {"New FMS", "Plain Sheet FMS", "Closed FMS", "Score File", "Visit Log"}  # not the one on hold
    assert left["New FMS"] == "Stages found, but not connected yet: nothing is planned in it yet: BSM AI looks again every day."
    assert "No stages" in left["Plain Sheet FMS"] and "does not open" in left["Closed FMS"]
    assert "Other" in left["Score File"] and "no Google Sheet" in left["Visit Log"]


@pytest.mark.db
def test_this_month_has_the_days_and_the_numbers_of_the_dashboard(many, monkeypatch):
    """A checklist with monthly tasks has two in a week and over twenty in its month; the company scores the month."""
    asyncio.run(dp.connect_all())
    monkeypatch.setattr(dp, "_today", lambda: date(2026, 12, 20))
    out = many.get("/api/fms/by-system", params={"weeks": 0}, headers=H(ADMIN)).json()
    assert (out["weeks"], out["start"], out["end"]) == (0, "2026-12-01", "2026-12-19")
    o, board = out["systems"][0], fms_dashboard.build(0)
    assert o["planned"] > 0 and (board["start"], board["end"]) == (out["start"], out["end"])
    assert {k: o[k] for k in ("planned", "done", "late", "score_pct")} == {k: board["total"][k] for k in ("planned", "done", "late", "score_pct")}
    jobs = many.get(f"/api/departments/{o['department_id']}/jobs", params={"system": o["system_id"], "week": out["start"], "weeks": 0}, headers=H(ADMIN)).json()
    assert len(jobs) == o["planned"]  # the count opens just its own jobs
    for tab in ("by-doer", "weak-spots"):
        got = many.get(f"/api/fms/{tab}", params={"weeks": 0}, headers=H(ADMIN)).json()
        assert (got["weeks"], got["start"], got["end"]) == (0, "2026-12-01", "2026-12-19")


def test_a_month_ends_yesterday_or_on_its_last_day(monkeypatch):
    monkeypatch.setattr(dp, "get_settings", lambda: dp.DEFAULT_SETTINGS)
    days = lambda week, today: dp.period(0, week, today)[1:]  # noqa: E731
    assert days(None, date(2026, 12, 31)) == (date(2026, 12, 1), date(2026, 12, 30))
    assert days(None, date(2027, 1, 1)) == (date(2026, 12, 1), date(2026, 12, 31))  # nothing of January is over yet
    assert days("2026-11-20", date(2026, 12, 31)) == (date(2026, 11, 1), date(2026, 11, 30))
    with pytest.raises(ValueError, match="No day of this month is over yet"):
        dp.period(0, "2027-02-01", date(2026, 12, 31))


@pytest.mark.db
def test_a_connected_system_without_jobs_in_the_period_is_still_listed(many, monkeypatch):
    asyncio.run(dp.connect_all())
    monkeypatch.setattr(dp, "_today", lambda: date(2027, 1, 15))
    o, = dp.by_system(weeks=1)["systems"]
    assert (o["planned"], o["score_pct"], o["late_now"], o["worst"]["days"]) == (0, None, 2, 42)


@pytest.mark.db
def test_by_system_shows_own_departments_only(many):
    from conftest import give_access
    from app import store
    asyncio.run(dp.connect_all())
    assert many.get("/api/fms/by-system", headers=H(USER)).status_code == 403
    assert many.get("/api/fms/by-system", params={"weeks": 12}, headers=H(ADMIN)).status_code == 400
    viewer, ids = "viewer@bhaskarsilkmills.in", {d["name"]: d["id"] for d in dp.list_departments()}
    give_access([viewer], {"fms": "view"}, [ids["Store"]])
    try:
        out = many.get("/api/fms/by-system", headers=H(viewer)).json()
        assert out["systems"] == [] and out["total"]["planned"] == 0
        assert {w["system"] for w in out["without"]} == {"Closed FMS", "Visit Log"}
        assert "Order" not in json.dumps(out) and [d["name"] for d in out["departments"]] == ["Store"]
    finally:
        store.execute("DELETE FROM accounts WHERE email=%s", (viewer,))


# ---- the bot -------------------------------------------------------------------------------------

@pytest.fixture
def bot(many):
    asyncio.run(dp.connect_all())
    ids = {d["name"]: d["id"] for d in dp.list_departments()}
    token = access.CURRENT.set(Person("ramesh@bhaskarsilkmills.in", False, {"chat": "view", "fms": "view"}, (ids["Production"],)))
    yield many
    access.CURRENT.reset(token)


def tab(**args):
    return asyncio.run(fms_chat.fms_sheet_tab(args))


@pytest.mark.db
def test_the_bot_knows_the_same_table(bot):
    out = fms_chat.fms_scores({"show": "systems"})
    o, = out["systems"]
    assert (o["system"], o["planned"], o["done"], o["score_pct"], o["avg_delay"], o["worst"]["days"]) == ("Order FMS", 4, 2, -62.5, 4.0, 6)
    assert out["total"]["planned"] == 4 and out["most_delayed"][0]["system"] == "Order FMS"
    assert {w["system"] for w in out["without_numbers"]} == {"New FMS", "Plain Sheet FMS", "Score File"}
    assert "Closed FMS" not in json.dumps(out) and "department_id" not in json.dumps(out)
    with pytest.raises(ToolInputError):
        fms_chat.fms_scores({"show": "systems", "department": "Store"})


@pytest.mark.db
def test_the_bot_reads_the_sheets_of_a_system_that_is_not_scored(bot):
    out = tab(system="Score File")
    assert out["sheet"] == "1 of 2" and [t["tab"] for t in out["tabs"]] == ["Summary"] and out["fms_tab"] == ""
    assert tab(system="Score File", sheet=2, tab="Rules")["rows_filled"] == 1
    with pytest.raises(ToolInputError, match="2 linked sheets"):
        tab(system="Score File", sheet=3)
    got = fms_chat.fms_systems({"query": "score file"})["systems"][0]
    assert got["state"] == "Not scored" and got["sheets"] == 2
    assert "sheet" not in tab(system="Order FMS")


@pytest.mark.db
def test_a_linked_sheet_of_another_department_stays_closed(bot):
    links = [{"kind": "Sheet", "url": SHEET.format("sheet-score-01")}, {"kind": "Sheet", "url": SHEET.format("sheet-closed-01")}]
    db.execute("UPDATE dept_systems SET links=%s WHERE name='Score File'", (json.dumps(links),))
    bot.books["sheet-closed-01"] = {"Secret": [["Party", "Amount"], ["Party A", "10"]]}
    with pytest.raises(ToolInputError, match="another department"):
        tab(system="Score File", sheet=2)


@pytest.mark.db
def test_a_linked_sheet_opens_with_the_admins_login_only_for_people_with_every_department(bot, monkeypatch):
    """The company list links it, but nobody shared it with BSM AI: a department viewer must not read it that way."""
    tried = []

    async def tabs(s):
        tried.append(s["source"])
        if s["source"] == "shared":
            raise ToolInputError("not in the shared folder")
        return ["Summary"]

    monkeypatch.setattr(dp, "TABS", tabs)
    with pytest.raises(ToolInputError, match="did not open"):
        tab(system="Score File")
    assert tried == ["shared"]
    access.CURRENT.set(Person("boss@bhaskarsilkmills.in", False, {"chat": "view", "fms": "view"}, ("*",)))
    assert [t["tab"] for t in tab(system="Score File")["tabs"]] == ["Summary"]
