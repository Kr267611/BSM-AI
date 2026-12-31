"""One system whose work is spread over several tabs: which tabs count together, and which are left out.
Made-up sheets and names only; nothing here talks to Google."""
import asyncio
import json
import time
from datetime import date, timedelta

import pytest
import fms_fakes
from test_fms_master_sync import ADMIN, H, HEAD, c, connect, env, row, systems  # noqa: F401 - env: fixture

from app import access, db, departments as dp, fms_chat, fms_layout, fms_tabs, store
from app.access import Person
from app.errors import ToolInputError

D = date(2026, 12, 1)
NAMES = ["Asha", "Bina", "Chetan", "Dev", "Esha", "Farid", "Gita", "Hari", "Isha", "Jai"]


def day(n):
    return (D + timedelta(days=n)).strftime("%d/%m/%Y") if n is not None else ""


def sheet(stages, rows, left=("S.No", "Candidate")):
    """A tab: `stages` = (name, doer); `rows` = (left cells, [(plan, actual), ...]) in days after 1 December."""
    top, head = [""] * len(left), list(left)
    for name, doer in stages:
        top += [f"{name} - {doer}", ""]
        head += ["Plan", "Actual"]
    return [top, head, *([*cells, *(day(x) for pair in pairs for x in pair)] for cells, pairs in rows)]


CALLS = [("S1 - Call", "HR Team"), ("S2 - Interview", "HR Team")]
JOINS = [("S1 - Offer", "HR Head"), ("S2 - Induction", "Trainer"), ("S3 - ID card", "Admin")]
SHORTLIST = sheet(CALLS, [([i + 1, n], [(i % 3, i % 3), (i % 3 + 1, None)]) for i, n in enumerate(NAMES)])
JOINING = sheet(JOINS, [([i + 1, n], [(i % 3 + 1, i % 3 + 3), (i % 3 + 2, i % 3 + 2), (i % 3 + 3, None)]) for i, n in enumerate(NAMES)])
OTHERS = ["Kavi", "Lata", "Mohan", "Nina", "Om", "Priya", "Qadir", "Rani", "Sonu", "Tara"]
LAST_YEAR = sheet(CALLS, [([i + 1, n], [(i - 400, i - 399), (i - 398, None)]) for i, n in enumerate(OTHERS)])
HELP = [["How to use this sheet"], ["1", "Fill the Actual date"]]


TODAY = date(2026, 12, 10)


def judged(**tabs):
    """The answer for each tab; the first one is the best one, `_` in a name is a space."""
    parts = fms_tabs.judge([fms_tabs.part(t.replace("_", " "), v, "Hiring") for t, v in tabs.items()], today=TODAY)
    return {p["tab"]: p for p in parts}


# ---- which tabs count ------------------------------------------------------------------------------

def test_a_tab_with_other_stages_and_other_jobs_counts_too():
    out = judged(Joining=JOINING, Shortlisting=SHORTLIST)
    assert [(p["pick"], p["ask"]) for p in out.values()] == [(True, ""), (True, "")]


@pytest.mark.parametrize("name", ["Data Feeder", "DATA FEEDER 2", "Datafeeder"])
def test_the_companys_score_tab_is_never_counted_and_nobody_is_asked(name):
    for grid in (SHORTLIST, LAST_YEAR):
        p = fms_tabs.judge([fms_tabs.part("Joining", JOINING, ""), fms_tabs.part(name, grid, "")], today=TODAY)[1]
        assert (p["pick"], p["ask"]) == (False, "") and "score tab" in p["note"]


def test_a_copy_by_its_name_is_left_out():
    p = judged(Joining=JOINING, Copy_of_Shortlisting=SHORTLIST)["Copy of Shortlisting"]
    assert (p["pick"], p["ask"]) == (False, "") and "copy" in p["note"]


def test_the_same_jobs_in_another_order_are_left_out():
    rows = [([n, i + 1], [(i % 3 + 1, None), (i % 3, i % 3)]) for i, n in enumerate(NAMES)]
    same = sheet([("Step 2 Interview", "X"), ("Step 1 Call", "X")], rows[::-1], left=("Name", "S.No"))
    p = judged(Shortlisting=SHORTLIST, All=same)["All"]
    assert (p["pick"], p["ask"]) == (False, "") and "Shortlisting" in p["note"]


def test_jobs_done_since_the_copy_was_made_are_still_the_same_jobs():
    then = sheet(CALLS, [([i + 1, n], [(i % 3, None), (i % 3 + 1, None)]) for i, n in enumerate(NAMES)])
    p = judged(Shortlisting=SHORTLIST, November=then)["November"]
    assert (p["pick"], p["ask"]) == (False, "")


MORE = sheet(CALLS + [("S3 - Test", "HR Team")],
             [([i + 1, n], [(i % 3, i % 3), (i % 3 + 1, None), (i % 3 + 5, None)]) for i, n in enumerate(NAMES)]
             + [([i + 11, f"{n} {i}"], [(9, None), (12, None), (14, None)]) for i, n in enumerate(OTHERS * 9)])


def read_once(**tabs):
    """How many jobs of each tab count, read as a connected system is."""
    parts = [p for p in judged(**tabs).values() if p["pick"]]
    read = [{"tab": t, "jobs": fms_layout.extract(tabs[t], x, "Hiring", t)[0], "marks": fms_tabs.marks(tabs[t], x)}
            for t, x in fms_tabs.together(parts[0]["tab"], fms_tabs.layout_of(parts))]
    fms_tabs.count_once(read)
    return {r["tab"]: len(r["jobs"]) for r in read}, read


def test_a_tab_with_some_of_the_jobs_counts_and_those_jobs_count_once():
    p = judged(Shortlisting=SHORTLIST, Recruitment=MORE)["Recruitment"]  # 20 of its 300 jobs, but all jobs of Shortlisting
    assert (p["pick"], p["ask"], p["note"]) == (True, "", "20 of its jobs are also in Shortlisting: they count once")
    assert read_once(Shortlisting=SHORTLIST, Recruitment=MORE)[0] == {"Shortlisting": 20, "Recruitment": 280}


def test_of_two_copies_of_a_job_the_done_one_counts():
    done = [r[:] for r in MORE]
    done[2][5] = day(3)  # Asha's interview, still open in Shortlisting
    got, read = read_once(Shortlisting=SHORTLIST, Recruitment=done)
    assert sum(got.values()) == 300 and got["Shortlisting"] == 19
    asha = [j for r in read for j in r["jobs"] if j.row_no == 3 and "Interview" in j.stage]
    assert [(j.tab, j.actual) for j in asha] == [("Recruitment", date(2026, 12, 4))]


def test_one_stage_that_is_in_both_tabs_counts_once():
    def tab(shared, own, first):
        stages = [(shared, "HR"), *((f"{own} {k}", "Trainer") for k in range(7))]
        return sheet(stages, [([i + 1, n], [(i % 3 + 1, i % 3 + 2), *((first + k, None) for k in range(7))]) for i, n in enumerate(NAMES)])
    # 1 of 8 stages, with another name: 10 of 80 jobs, seen from either side
    both = {"Shortlisting": tab("Interview", "Test", 20), "Joining": tab("Step 1: interviewed", "Training", 40)}
    p = judged(**both)["Joining"]
    assert (p["pick"], p["ask"]) == (True, "") and p["note"].startswith("10 of its jobs are also in Shortlisting")
    got, read = read_once(**both)
    assert got == {"Shortlisting": 80, "Joining": 70} and not any("interviewed" in j.stage for j in read[1]["jobs"])


def test_big_tabs_are_judged_fast():
    def big(tab, first):
        rows = [([i, f"{tab} {i}", f"Buyer {i % 40}"], [(i % 300 + k, i % 300 + k) for k in range(5)]) for i in range(first, first + 3000)]
        return fms_tabs.part(tab, sheet([(f"{tab} {k}", "Asha") for k in range(5)], rows, left=("S.No", "Lot", "Party")), "")
    parts = [big(t, 1) for t in "ABCD"]
    began = time.perf_counter()
    assert [p["pick"] for p in fms_tabs.judge(parts, today=TODAY)] == [True] * 4
    assert time.perf_counter() - began < 3 and "marks" not in parts[0]  # nothing big is kept


def test_an_older_list_of_the_same_work_is_left_out_also_when_it_comes_first():
    for tabs in ({"FMS": SHORTLIST, "FMS_2025": LAST_YEAR}, {"FMS": LAST_YEAR, "FMS_2026": SHORTLIST}):
        out = judged(**tabs)
        old, = (p for p in out.values() if not p["pick"])
        assert old["to"] == "2025-11-07" and old["ask"] == "" and len(out) == 2
        assert old["note"] == "an older list of the same work: its last job was planned for 7 Nov 2025"


def test_lists_of_the_same_work_that_are_both_in_use_count_together():
    november = sheet(CALLS, [([i + 1, n], [(i - 30, i - 29), (i - 28, None)]) for i, n in enumerate(OTHERS)])
    p = judged(December=SHORTLIST, November=november)["November"]
    assert (p["pick"], p["ask"], p["note"]) == (True, "", "the same stages as December, with other jobs")


def test_plan_dates_far_ahead_do_not_make_the_present_list_an_old_one():
    ahead = sheet(CALLS, [([i + 1, n], [(i, None), (400, None)]) for i, n in enumerate(OTHERS)])
    assert all(p["pick"] for p in judged(FMS=SHORTLIST, FMS_2=ahead).values())


def test_equal_serial_numbers_and_dates_do_not_make_two_jobs_the_same():
    other = sheet(JOINS[:2], [([i + 1, n], [(i % 3, i % 3), (i % 3 + 1, None)]) for i, n in enumerate(OTHERS)])
    assert judged(Shortlisting=SHORTLIST, Joining=other)["Joining"]["pick"] is True


def test_rows_without_a_name_are_compared_by_stage_and_dates():
    def bare(stages, first):
        return sheet(stages, [([i + 1, "Yes"], [(first + i, first + i + 1)]) for i in range(10)])
    out = judged(FMS=bare(CALLS[:1], 0), Joining=bare(JOINS[:1], 0), Again=bare(CALLS[:1], 0))
    assert [(p["pick"], p["ask"]) for p in out.values()] == [(True, ""), (True, ""), (False, "")]
    assert out["Again"]["note"] == "the same jobs as in FMS"


def test_a_tab_still_empty_counts_only_with_stages_of_its_own():
    out = judged(Shortlisting=SHORTLIST, Joining=sheet(JOINS, []), Next_year=sheet(CALLS, []))
    assert [(p["pick"], p["ask"]) for p in out.values()] == [(True, ""), (True, ""), (False, "")]


def test_a_stage_name_used_for_two_kinds_of_work_gets_its_tab():
    def lay(*names):
        return {"stages": [{"name": n} for n in names]}

    def names(*layouts):
        first, *rest = layouts
        got = fms_tabs.together("A", {**first, "more": [{"tab": t, "layout": x} for t, x in zip("BC", rest)]})
        return [(t, [s["name"] for s in x["stages"]]) for t, x in got]
    assert names(lay("Call", "Follow up"), lay("Offer", "follow up")) == [("A", ["Call", "Follow up (A)"]), ("B", ["Offer", "follow up (B)"])]
    assert names(lay("Call", "Offer"), lay("Call", "Offer")) == [("A", ["Call", "Offer"]), ("B", ["Call", "Offer"])]  # one list per month


# ---- connecting them ---------------------------------------------------------------------------------

@pytest.fixture
def hiring(env, monkeypatch):  # noqa: F811
    """A hiring system whose work is in two tabs, and one simple system."""
    books = {"sheet-hiring-01": {"How to use": HELP, "Shortlisting": SHORTLIST, "Joining": JOINING, "Data Feeder": SHORTLIST},
             "sheet-order-01": {"FMS": SHORTLIST}}
    env.grid["rows"] = [HEAD, row("Hiring FMS", "HR", "Roll out", "FMS", "sheet-hiring-01"),
                        row("Order FMS", "Production", "Roll out", "FMS", "sheet-order-01")]
    env.books, env.full = books, []

    def book(s):
        if s["spreadsheet_id"] not in books:
            raise ToolInputError("no access")
        return books[s["spreadsheet_id"]]

    async def tabs(s):
        return list(book(s))

    async def reader(s):
        if s["tab"] not in book(s):
            raise ToolInputError(f"Tab '{s['tab']}' not found.")
        env.full.append(s["tab"])
        return [list(r) for r in book(s)[s["tab"]]]

    async def heads(s, names, raw=False):
        return {t: [[str(v) for v in r] for r in book(s)[t][:dp.HEAD_ROWS]] for t in names}

    async def formulas(s, names):
        return {t: [] for t in names}  # the score tab's formulas name no tab; test_fms_company_score.py has some that do

    for name, fn in (("TABS", tabs), ("READER", reader), ("HEADS", heads), ("FORMULAS", formulas)):
        monkeypatch.setattr(dp, name, fn)
    monkeypatch.setattr(dp, "_today", lambda: date(2026, 12, 10))
    connect(env)
    return env


def saved(name="Hiring FMS"):
    return db.rows("SELECT * FROM dept_systems WHERE name=%s", (name,))[0]


def seen(env, name="Hiring FMS"):  # noqa: F811
    return systems(env)[1][name]


def counts(name="Hiring FMS"):
    return {r["tab"]: r["n"] for r in db.rows(
        "SELECT tab, COUNT(*) AS n FROM warehouse.dept_stage_jobs WHERE system_id=%s GROUP BY tab", (saved(name)["id"],))}


@pytest.mark.db
def test_all_work_tabs_are_counted_together_by_itself(hiring):
    assert asyncio.run(dp.connect_all()) == {"total": 2, "connected": 2, "failed": 0}
    assert counts() == {"Joining": 30, "Shortlisting": 20}
    s = seen(hiring)
    assert s["state"] == "juda" and s["counted"] == ["Joining", "Shortlisting"]
    assert "Data Feeder" not in hiring.full  # its name is enough
    line = next(x for x in dp.by_system(1, "2026-11-30")["systems"] if x["system"] == "Hiring FMS")
    assert line["planned"] == 50 and line["worst"]["tab"] in ("Joining", "Shortlisting")
    detail = next(x for d in dp.list_departments() for x in dp.department_detail(d["id"])["systems"] if x["name"] == "Hiring FMS")
    assert detail["stages"] == 5 and detail["tab"] == "Joining, Shortlisting"
    rows = dp.jobs(saved()["department_id"], saved()["id"])
    assert {(j["tab"], j["stage"]) for j in rows if j["row_no"] == 3} == {
        ("Shortlisting", "S1 - Call"), ("Shortlisting", "S2 - Interview"),
        ("Joining", "S1 - Offer"), ("Joining", "S2 - Induction"), ("Joining", "S3 - ID card")}


@pytest.mark.db
def test_a_simple_system_stays_as_it_was(hiring):
    asyncio.run(dp.connect_all())
    s = saved("Order FMS")
    assert s["tab"] == "FMS" and "more" not in json.loads(s["layout"]) and counts("Order FMS") == {"FMS": 20}


@pytest.mark.db
def test_the_panel_shows_every_tab_with_stages_and_why(hiring):
    hiring.books["sheet-hiring-01"]["Shortlisting 2025"] = LAST_YEAR
    asyncio.run(dp.autodetect_all())
    p = seen(hiring)["proposal"]
    assert {x["tab"]: (x["pick"], x["jobs"]) for x in p["parts"]} == {
        "Joining": (True, 30), "Shortlisting": (True, 20), "Shortlisting 2025": (False, 20), "Data Feeder": (False, None)}
    assert p["to_check"] == [] and "older list" in next(x["note"] for x in p["parts"] if x["tab"] == "Shortlisting 2025")
    assert p["jobs"] == 50 and "layout" not in p["parts"][0] and p["also"] == ["Shortlisting 2025", "Data Feeder"]
    assert [x["name"] for x in p["parts"][0]["stages"]] == ["S1 - Offer", "S2 - Induction", "S3 - ID card"]


@pytest.mark.db
def test_jobs_that_two_tabs_share_are_scored_once(hiring):
    own = [([i + 101, f"{n} own"], [(i % 3, None), (i % 3 + 1, None)]) for i, n in enumerate(NAMES * 3)]
    hiring.books["sheet-hiring-01"] = {"Shortlisting": SHORTLIST + sheet(CALLS, own)[2:], "Recruitment": MORE}
    asyncio.run(dp.connect_all())
    s = saved()
    assert counts() == {"Recruitment": 300, "Shortlisting": 60}  # its other 20 are in Recruitment
    layout = json.loads(s["layout"])
    assert [m["layout"].get("once") for m in layout["more"]] == [True]
    old = {**layout, "reader": 1, "more": [{**m, "layout": {**m["layout"], "reader": 1}} for m in layout["more"]]}
    db.execute("UPDATE dept_systems SET layout=%s WHERE id=%s", (json.dumps(old), s["id"]))
    assert asyncio.run(dp.refresh_system(s["id"]))["ok"] and sum(counts().values()) == 360  # also after a newer reader looked


@pytest.mark.db
def test_a_person_changes_the_ticks_before_connecting(hiring):
    hiring.books["sheet-hiring-01"]["Shortlisting 2025"] = LAST_YEAR
    asyncio.run(dp.autodetect_all())
    url = f"/api/fms/systems/{saved()['id']}/accept"
    for tabs in ([], ["Nope"], ["Shortlisting", "Shortlisting"]):
        assert hiring.post(url, json={"tabs": tabs}, headers=H(ADMIN)).status_code == 400
    r = hiring.post(url, json={"tabs": ["Shortlisting", "Shortlisting 2025"]}, headers=H(ADMIN))
    assert r.status_code == 200 and r.json()["refresh"]["ok"], r.text
    assert counts() == {"Shortlisting": 20, "Shortlisting 2025": 20}
    assert {j["stage"] for j in dp.jobs(saved()["department_id"], saved()["id"])} == {"S1 - Call", "S2 - Interview"}  # one process, two lists


@pytest.mark.db
def test_only_the_score_tab_has_stages_is_asked_about(hiring):
    hiring.books["sheet-hiring-01"] = {"How to use": HELP, "Data Feeder": SHORTLIST}
    asyncio.run(dp.connect_all())
    assert seen(hiring)["state"] == "setup_baaki"
    assert seen(hiring)["proposal"]["to_check"] == ["the only tab with stages is Data Feeder, the company's own score tab"]


DEC = 46357  # 1 December 2026 as Google gives it
FEEDER = [["", "", "", "", "Planned", "Actual", "", "", "Planned", "Actual"], [],
          *[["", "", "", "", *([DEC + i + .5, "" if i % 2 else DEC + i + .6] if i < 8 else ["", ""]), "", "",
             *([DEC + i - 1, "" if i % 2 == 0 else DEC + i - 1] if i else ["", ""])] for i in range(9)]]  # the second list is a row lower


def test_a_score_tab_lists_every_job_twice_and_it_counts_once():
    """"Data Feeder" has the jobs as copied and once more as plain days, for its formulas."""
    p = fms_tabs.part("Data Feeder", FEEDER, "Delegation")
    assert len(p["layout"]["stages"]) == 1 and len(p["jobs"]) == 8
    other = [[*r[:8], *([r[8] + 30, ""] if i > 2 else r[8:])] for i, r in enumerate(FEEDER)]
    assert len(fms_tabs.part("Data Feeder", other, "Two lists")["jobs"]) == 16  # not the same jobs
    assert len(fms_tabs.part("FMS", FEEDER, "A work tab")["jobs"]) == 16  # two steps planned for the same day


@pytest.mark.db
def test_a_newer_reader_does_not_bring_the_second_list_back(hiring):
    hiring.books["sheet-hiring-01"] = {"Data Feeder": FEEDER}
    asyncio.run(dp.connect_all())
    asyncio.run(dp.accept(saved()["id"]))
    assert counts() == {"Data Feeder": 8}
    db.execute("UPDATE dept_systems SET layout=%s WHERE id=%s", (json.dumps({**json.loads(saved()["layout"]), "reader": 1}), saved()["id"]))
    assert asyncio.run(dp.refresh_system(saved()["id"]))["ok"] and counts() == {"Data Feeder": 8}


@pytest.mark.db
def test_two_systems_of_one_sheet_are_not_shared_out_by_guess(hiring):
    hiring.grid["rows"].append(row("Joining FMS", "HR", "Roll out", "FMS", "sheet-hiring-01"))
    asyncio.run(dp.sync_master())
    asyncio.run(dp.connect_all())
    s = systems(hiring)[1]
    assert (s["Hiring FMS"]["state"], s["Joining FMS"]["state"], s["Order FMS"]["state"]) == ("setup_baaki", "setup_baaki", "juda")
    assert s["Hiring FMS"]["proposal"]["to_check"][0] == "Joining FMS uses the same sheet: which tabs belong to which system?"


@pytest.mark.db
def test_a_tab_counted_in_another_system_is_named(hiring):
    hiring.grid["rows"].append(row("Joining FMS", "HR", "Roll out", "FMS", "sheet-hiring-01"))
    asyncio.run(dp.sync_master())
    asyncio.run(dp.autodetect_all())
    asyncio.run(dp.accept(saved("Joining FMS")["id"], ["Shortlisting"]))
    assert "the tab Shortlisting is already counted in Joining FMS" in seen(hiring)["proposal"]["to_check"]


@pytest.mark.db
def test_many_tabs_with_stages_are_not_all_read(hiring):
    book = {f"Party {i}": sheet([(f"S1 - Work {i}", "Asha")], [([1, f"{n} {i}"], [(i, None)]) for n in NAMES]) for i in range(24)}
    hiring.books["sheet-hiring-01"] = book
    p = asyncio.run(dp.propose(saved()["id"]))
    assert len(hiring.full) == fms_tabs.MAX_READ == 20 and len(p["parts"]) == 24
    asked = seen(hiring)["proposal"]["to_check"]
    assert len(asked) == 1 and asked[0].startswith("4 more tabs have stages and were not read: Party ")


# ---- reading them again --------------------------------------------------------------------------------

@pytest.mark.db
def test_one_changed_tab_keeps_the_last_numbers_and_is_named(hiring):
    asyncio.run(dp.connect_all())
    book = hiring.books["sheet-hiring-01"]
    book["Shortlisting"] = [["", *r] for r in SHORTLIST]  # a column was put in
    book["Joining"] = JOINING[:5]
    out = asyncio.run(dp.refresh_system(saved()["id"]))
    assert out == {"ok": False, "error": f"{dp.LAYOUT_CHANGED} (tab Shortlisting)"}
    assert counts() == {"Joining": 30, "Shortlisting": 20} and seen(hiring)["state"] == "layout_badla"
    book["Shortlisting"] = SHORTLIST
    assert asyncio.run(dp.refresh_system(saved()["id"]))["ok"] and counts() == {"Joining": 9, "Shortlisting": 20}
    del book["Shortlisting"]
    assert "Shortlisting" in asyncio.run(dp.refresh_system(saved()["id"]))["error"] and counts()["Shortlisting"] == 20


@pytest.mark.db
def test_the_skill_describes_every_tab(hiring):
    asyncio.run(dp.connect_all())
    text = store.get_skill(dp.skill_id(saved()["id"]))["content"]
    assert "Sheet tabs: Joining, Shortlisting" in text and "counted together" in text
    assert text.index("### Joining") < text.index("S3 - ID card") < text.index("### Shortlisting") < text.index("S2 - Interview")
    asyncio.run(dp.redraft_skill(saved()["id"]))
    assert store.get_skill(dp.skill_id(saved()["id"]))["content"] == text


# ---- systems from before ---------------------------------------------------------------------------------

def look_before(name, **changes):
    """The answer as it was saved before BSM AI could count several tabs."""
    p = json.loads(saved(name)["proposal"])
    p["layout"].pop("more", None)
    old = {k: v for k, v in p.items() if k not in ("parts", "layouts", "ask", "reader")}
    db.execute("UPDATE dept_systems SET proposal=%s WHERE name=%s", (json.dumps({**old, **changes}), name))


@pytest.mark.db
def test_a_sheet_looked_at_before_is_looked_at_again_once(hiring):
    asyncio.run(dp.autodetect_all())
    look_before("Hiring FMS", also=["Shortlisting", "Data Feeder"])
    look_before("Order FMS", also=["Copy of FMS"])
    assert asyncio.run(dp.autodetect_all(only_new=True))["total"] == 2
    assert seen(hiring)["proposal"]["to_check"] == [] and len(seen(hiring)["proposal"]["parts"]) == 3
    assert asyncio.run(dp.autodetect_all(only_new=True))["total"] == 0
    look_before("Order FMS", also=[], tab="Data Feeder")  # the score tab was taken for the work
    assert asyncio.run(dp.autodetect_all(only_new=True))["total"] == 1 and seen(hiring, "Order FMS")["proposal"]["tab"] == "FMS"


@pytest.mark.db
def test_a_system_connected_with_one_tab_gets_the_others_by_itself(hiring):
    asyncio.run(dp.autodetect_all())
    look_before("Hiring FMS", also=["Shortlisting", "Copy of Joining", "Data Feeder"])
    asyncio.run(dp.accept(saved()["id"]))
    layout = json.loads(saved()["layout"])
    layout["stages"][0].update(doer="Meena", answered=True)  # what a person said stays
    db.execute("UPDATE dept_systems SET layout=%s WHERE id=%s", (json.dumps(layout), saved()["id"]))
    assert counts() == {"Joining": 30} and asyncio.run(dp.settle_tabs()) == 1
    assert counts() == {"Joining": 30, "Shortlisting": 20} and seen(hiring)["counted"] == ["Joining", "Shortlisting"]
    assert "Meena" in {j["doer"] for j in dp.jobs(saved()["department_id"], saved()["id"])}
    hiring.full.clear()
    assert asyncio.run(dp.settle_tabs()) == 0 and hiring.full == []  # decided once


@pytest.mark.db
def test_a_person_s_choice_of_tabs_is_not_changed_by_itself(hiring):
    asyncio.run(dp.autodetect_all())
    found = asyncio.run(dp.preview("sheet-hiring-01", "", "shared", ADMIN, saved()["id"]))
    parts = {p["tab"]: p for p in found["parts"]}
    assert [t for t, p in parts.items() if p["pick"]] == ["Joining", "Shortlisting"] and "more" not in found["layout"]
    assert parts["Shortlisting"]["header"][:3] == ["S.No", "Candidate", "Plan"] and parts["Data Feeder"]["layout"]["stages"]

    def put(more):
        return hiring.put(f"/api/fms/systems/{saved()['id']}/setup", headers=H(ADMIN), json={
            "source": "shared", "spreadsheet_id": "sheet-hiring-01", "tab": "Joining", "layout": parts["Joining"]["layout"],
            "more": [{"tab": t, "layout": parts[t]["layout"]} for t in more]})

    def a_day_later():
        db.execute("UPDATE dept_methods SET extra_at=0")
        asyncio.run(dp.learn_methods())
        return asyncio.run(dp.settle_tabs())
    assert put(["Joining"]).status_code == 400  # the same tab twice
    assert put(["Shortlisting"]).json()["refresh"]["ok"] and counts() == {"Joining": 30, "Shortlisting": 20}
    assert put([]).json()["refresh"]["ok"]  # only one tab, on purpose
    assert a_day_later() == 0 and counts() == {"Joining": 30}
    # a tab that came in since is looked at; the one that was left out stays out
    hiring.books["sheet-hiring-01"].update({"Exit": sheet([("S1 - Exit talk", "HR Head")], [([1, n], [(3, None)]) for n in NAMES]), "Notes": HELP})
    assert a_day_later() == 1 and counts() == {"Joining": 30, "Exit": 10}
    assert a_day_later() == 0


@pytest.mark.db
def test_the_score_tab_counted_by_mistake_makes_way_for_the_work(hiring):
    asyncio.run(dp.autodetect_all())
    feeder = json.loads(saved()["proposal"])["layouts"]["Data Feeder"]
    look_before("Hiring FMS", also=["Joining"], tab="Data Feeder", layout=feeder)
    asyncio.run(dp.accept(saved()["id"]))
    assert counts() == {"Data Feeder": 20}
    assert asyncio.run(dp.settle_tabs()) == 1 and counts() == {"Joining": 30, "Shortlisting": 20}


@pytest.mark.db
def test_a_sheet_that_can_t_be_looked_through_now_waits_a_day(hiring, monkeypatch):
    asyncio.run(dp.autodetect_all())
    look_before("Hiring FMS", also=["Shortlisting"])
    asyncio.run(dp.accept(saved()["id"]))
    tries, works = [], dp.HEADS

    async def broken(s, names, raw=False):
        tries.append(1)
        raise ToolInputError(monkey)
    monkeypatch.setattr(dp, "HEADS", broken)
    monkey = "Google API error (429): Quota exceeded"
    assert [asyncio.run(dp.settle_tabs()) for _ in range(2)] == [0, 0] and len(tries) == 2  # busy: next time
    monkey = "no access"
    assert [asyncio.run(dp.settle_tabs()) for _ in range(2)] == [0, 0] and len(tries) == 3
    monkeypatch.setattr(dp, "HEADS", works)
    now = time.time()
    monkeypatch.setattr(dp.time, "time", lambda: now + 25 * 3600)
    assert asyncio.run(dp.settle_tabs()) == 1 and counts() == {"Joining": 30, "Shortlisting": 20}


@pytest.mark.db
def test_tabs_a_person_chooses_meanwhile_stay(hiring, monkeypatch):
    asyncio.run(dp.autodetect_all())
    look_before("Hiring FMS", also=["Shortlisting"])
    asyncio.run(dp.accept(saved()["id"]))
    judge = fms_tabs.judge

    def slow(*a, **kw):  # the form is saved while BSM AI still reads the tabs
        db.execute("UPDATE dept_systems SET proposal='' WHERE id=%s", (saved()["id"],))
        return judge(*a, **kw)
    monkeypatch.setattr(fms_tabs, "judge", slow)
    assert asyncio.run(dp.settle_tabs()) == 0 and counts() == {"Joining": 30}


@pytest.mark.db
def test_new_systems_are_found_and_connected_without_a_button(hiring):
    asyncio.run(dp.by_itself())
    assert {n: s["state"] for n, s in systems(hiring)[1].items()} == {"Hiring FMS": "juda", "Order FMS": "juda"}
    hiring.grid["rows"].append(row("Empty FMS", "HR", "Roll out", "FMS", "sheet-empty-01"))
    hiring.books["sheet-empty-01"] = {"FMS": sheet(CALLS, [])}
    asyncio.run(dp.sync_master())
    asyncio.run(dp.by_itself())
    s = seen(hiring, "Empty FMS")
    assert s["state"] == "setup_baaki" and s["proposal"]["to_check"] == ["nothing is planned in it yet: BSM AI looks again every day"]
    hiring.books["sheet-empty-01"]["FMS"] = SHORTLIST  # people began to use it
    asyncio.run(dp.by_itself())
    assert seen(hiring, "Empty FMS")["state"] == "setup_baaki"
    p = json.loads(saved("Empty FMS")["proposal"])
    db.execute("UPDATE dept_systems SET proposal=%s WHERE name='Empty FMS'", (json.dumps({**p, "at": p["at"] - 25 * 3600}),))
    asyncio.run(dp.by_itself())
    assert seen(hiring, "Empty FMS")["state"] == "juda" and counts("Empty FMS") == {"FMS": 20}


@pytest.mark.db
def test_the_form_does_not_tick_a_tab_that_counts_in_another_system(hiring):
    hiring.grid["rows"].append(row("Joining FMS", "HR", "Roll out", "FMS", "sheet-hiring-01"))
    asyncio.run(dp.sync_master())
    asyncio.run(dp.autodetect_all())
    asyncio.run(dp.accept(saved("Joining FMS")["id"], ["Joining"]))

    def ticks(**who):
        r = hiring.post("/api/departments/systems/preview", headers=H(ADMIN), json={"spreadsheet_id": "sheet-hiring-01", **who})
        return {p["tab"]: (p["pick"], p["note"]) for p in r.json()["parts"] if p["tab"] != "Data Feeder"}
    assert ticks(system_id=saved()["id"]) == {"Joining": (False, "already counted in Joining FMS"), "Shortlisting": (True, "")}
    assert ticks() == {"Joining": (False, "already counted in another system"), "Shortlisting": (True, "")}
    assert ticks(system_id=saved("Joining FMS")["id"])["Joining"] == (True, "")


@pytest.mark.db
def test_jobs_read_before_keep_their_tab(hiring):
    asyncio.run(dp.connect_all())
    db.execute("UPDATE warehouse.dept_stage_jobs SET tab=''")
    assert {j["tab"] for j in dp.jobs(saved("Order FMS")["department_id"], saved("Order FMS")["id"])} == {"FMS"}


# ---- Ask FMS -----------------------------------------------------------------------------------------------

@pytest.mark.db
def test_ask_fms_knows_every_counted_tab(hiring, monkeypatch):
    asyncio.run(dp.connect_all())
    asked = []

    class IO:
        async def get(self, sid, ranges):
            asked.append(ranges)
            return {"ranges": [{"values": [["", "S1"], ["Candidate", "Plan"]]}, *({"values": [["Asha", "x"]]} for _ in ranges[1:])]}
    monkeypatch.setattr(fms_chat, "sheet_io", lambda s: IO())

    async def shown(s):
        return await dp.READER(s)
    monkeypatch.setattr(dp, "SHOWN", shown)
    token = access.CURRENT.set(Person("ramesh@bhaskarsilkmills.in", False, {"chat": "view", "fms": "view"}, (saved()["department_id"],)))
    try:
        s, = fms_chat.fms_systems({"query": "Hiring"})["systems"]
        assert s["tab"] == "Joining, Shortlisting" and len(s["stages"]) == 5
        tab = asyncio.run(fms_chat.fms_sheet_tab({"system": "Hiring FMS", "tab": "Joining"}))
        assert tab["fms_tab"] == "Joining, Shortlisting"
        with pytest.raises(ToolInputError, match="Joining, Shortlisting"):
            asyncio.run(fms_chat.fms_sheet_rows({"system": "Hiring FMS", "rows": [4]}))
        out = asyncio.run(fms_chat.fms_sheet_rows({"system": "Hiring FMS", "rows": [4], "tab": "Shortlisting"}))
        assert out["tab"] == "Shortlisting" and asked == [["'Shortlisting'!1:2", "'Shortlisting'!4:4"]]
        late = fms_chat.fms_scores({"system": "Hiring FMS", "show": "jobs", "late_only": True})
        assert late["rows"][0]["tab"] in ("Joining", "Shortlisting")
    finally:
        access.CURRENT.reset(token)
