"""One system whose work is spread over several tabs: which tabs count together, and which are left out.
Made-up sheets and names only; nothing here talks to Google."""
import asyncio
import json
import time
from datetime import date, timedelta

import pytest
import fms_fakes
from test_fms_master_sync import ADMIN, H, HEAD, c, connect, env, row, systems  # noqa: F401 - env: fixture

from app import access, db, departments as dp, fms_chat, fms_tabs, store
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


def judged(**tabs):
    """The answer for each tab; the first one is the best one, `_` in a name is a space."""
    parts = fms_tabs.judge([fms_tabs.part(t.replace("_", " "), v, "Hiring") for t, v in tabs.items()])
    return {p["tab"]: p for p in parts}


# ---- which tabs count ------------------------------------------------------------------------------

def test_a_tab_with_other_stages_and_other_jobs_counts_too():
    out = judged(Joining=JOINING, Shortlisting=SHORTLIST)
    assert [(p["pick"], p["ask"]) for p in out.values()] == [(True, ""), (True, "")]


@pytest.mark.parametrize("name", ["Data Feeder", "DATA FEEDER 2", "Datafeeder"])
def test_the_companys_score_tab_is_never_counted_and_nobody_is_asked(name):
    for grid in (SHORTLIST, LAST_YEAR):
        p = fms_tabs.judge([fms_tabs.part("Joining", JOINING, ""), fms_tabs.part(name, grid, "")])[1]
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


def test_a_tab_with_some_of_the_jobs_is_asked_about_from_either_side():
    more = sheet(CALLS + [("S3 - Test", "HR Team")],
                 [([i + 1, n], [(i % 3, i % 3), (i % 3 + 1, None), (i % 3 + 5, None)]) for i, n in enumerate(NAMES)]
                 + [([i + 11, f"{n} {i}"], [(9, None), (12, None), (14, None)]) for i, n in enumerate(OTHERS * 9)])
    p = judged(Shortlisting=SHORTLIST, Recruitment=more)["Recruitment"]  # 20 of its 300 jobs, but all jobs of Shortlisting
    assert p["pick"] is False and p["ask"] == "20 of the 300 jobs in the tab Recruitment are also in Shortlisting"


def test_one_stage_that_is_in_both_tabs_is_asked_about():
    def tab(shared, own, first):
        stages = [(shared, "HR"), *((f"{own} {k}", "Trainer") for k in range(7))]
        return sheet(stages, [([i + 1, n], [(i % 3 + 1, i % 3 + 2), *((first + k, None) for k in range(7))]) for i, n in enumerate(NAMES)])
    # 1 of 8 stages, with another name: 10 of 80 jobs, seen from either side
    p = judged(Shortlisting=tab("Interview", "Test", 20), Joining=tab("Step 1: interviewed", "Training", 40))["Joining"]
    assert p["pick"] is False and p["ask"] == "10 of the 80 jobs in the tab Joining are also in Shortlisting"


def test_big_tabs_are_judged_fast():
    def big(tab, first):
        rows = [([i, f"{tab} {i}", f"Buyer {i % 40}"], [(i % 300 + k, i % 300 + k) for k in range(5)]) for i in range(first, first + 3000)]
        return fms_tabs.part(tab, sheet([(f"{tab} {k}", "Asha") for k in range(5)], rows, left=("S.No", "Lot", "Party")), "")
    parts = [big(t, 1) for t in "ABCD"]
    began = time.perf_counter()
    assert [p["pick"] for p in fms_tabs.judge(parts)] == [True] * 4
    assert time.perf_counter() - began < 3 and "marks" not in parts[0]  # nothing big is kept


def test_the_same_stages_with_other_jobs_are_asked_about():
    p = judged(FMS=SHORTLIST, FMS_2025=LAST_YEAR)["FMS 2025"]
    assert p["pick"] is False and p["ask"] == "the tab FMS 2025 has the same stages as FMS, but other jobs"
    assert (p["from"], p["to"]) == ("2025-10-27", "2025-11-07")


def test_equal_serial_numbers_and_dates_do_not_make_two_jobs_the_same():
    other = sheet(JOINS[:2], [([i + 1, n], [(i % 3, i % 3), (i % 3 + 1, None)]) for i, n in enumerate(OTHERS)])
    assert judged(Shortlisting=SHORTLIST, Joining=other)["Joining"]["pick"] is True


def test_a_tab_that_cannot_be_compared_is_asked_about():
    bare = sheet(JOINS[:1], [([i + 1, "Yes"], [(i, None)]) for i in range(10)])
    p = judged(Shortlisting=SHORTLIST, Joining=bare)["Joining"]
    assert p["pick"] is False and p["ask"].startswith("BSM AI can't tell whether the jobs in the tab Joining")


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
    assert s["state"] == "juda" and s["counted"] == ["Joining", "Shortlisting"] and s["uncounted"] == []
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
    asyncio.run(dp.connect_all())
    p = seen(hiring)["proposal"]
    assert {x["tab"]: (x["pick"], x["jobs"]) for x in p["parts"]} == {
        "Joining": (True, 30), "Shortlisting": (True, 20), "Shortlisting 2025": (False, 20), "Data Feeder": (False, None)}
    assert p["to_check"] == ["the tab Shortlisting 2025 has the same stages as Shortlisting, but other jobs"]
    assert p["jobs"] == 50 and "layout" not in p["parts"][0] and p["also"] == ["Shortlisting 2025", "Data Feeder"]
    assert [x["name"] for x in p["parts"][0]["stages"]] == ["S1 - Offer", "S2 - Induction", "S3 - ID card"]


@pytest.mark.db
def test_a_person_changes_the_ticks_before_connecting(hiring):
    hiring.books["sheet-hiring-01"]["Shortlisting 2025"] = LAST_YEAR
    asyncio.run(dp.autodetect_all())
    url = f"/api/fms/systems/{saved()['id']}/accept"
    for tabs in ([], ["Nope"], ["Shortlisting", "Shortlisting"]):
        assert hiring.post(url, json={"tabs": tabs}, headers=H(ADMIN)).status_code == 400
    r = hiring.post(url, json={"tabs": ["Shortlisting", "Shortlisting 2025"]}, headers=H(ADMIN))
    assert r.status_code == 200 and r.json()["refresh"]["ok"], r.text
    assert counts() == {"Shortlisting": 20, "Shortlisting 2025": 20} and seen(hiring)["uncounted"] == []
    assert {j["stage"] for j in dp.jobs(saved()["department_id"], saved()["id"])} == {"S1 - Call", "S2 - Interview"}  # one process, two lists


@pytest.mark.db
def test_only_the_score_tab_has_stages_is_asked_about(hiring):
    hiring.books["sheet-hiring-01"] = {"How to use": HELP, "Data Feeder": SHORTLIST}
    asyncio.run(dp.connect_all())
    assert seen(hiring)["state"] == "setup_baaki"
    assert seen(hiring)["proposal"]["to_check"] == ["the only tab with stages is Data Feeder, the company's own score tab"]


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
    book = {f"Party {i}": sheet([(f"S1 - Work {i}", "Asha")], [([1, f"{n} {i}"], [(i, None)]) for n in NAMES]) for i in range(12)}
    hiring.books["sheet-hiring-01"] = book
    p = asyncio.run(dp.propose(saved()["id"]))
    assert len(hiring.full) == fms_tabs.MAX_READ == 8 and len(p["parts"]) == 12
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
    assert seen(hiring)["proposal"]["to_check"] == ["stages are also in the tab Shortlisting"]
    assert asyncio.run(dp.autodetect_all(only_new=True))["total"] == 2
    assert seen(hiring)["proposal"]["to_check"] == [] and len(seen(hiring)["proposal"]["parts"]) == 3
    assert asyncio.run(dp.autodetect_all(only_new=True))["total"] == 0
    look_before("Order FMS", also=[], tab="Data Feeder")  # the score tab was taken for the work
    assert asyncio.run(dp.autodetect_all(only_new=True))["total"] == 1 and seen(hiring, "Order FMS")["proposal"]["tab"] == "FMS"


@pytest.mark.db
def test_a_connected_system_names_the_tabs_it_does_not_count_until_a_person_decides(hiring):
    asyncio.run(dp.autodetect_all())
    look_before("Hiring FMS", also=["Shortlisting", "Copy of Joining", "Data Feeder"])
    asyncio.run(dp.accept(saved()["id"]))
    assert counts() == {"Joining": 30} and seen(hiring)["uncounted"] == ["Shortlisting"]
    found = asyncio.run(dp.preview("sheet-hiring-01", "", "shared", ADMIN, saved()["id"]))
    parts = {p["tab"]: p for p in found["parts"]}
    assert [t for t, p in parts.items() if p["pick"]] == ["Joining", "Shortlisting"] and "more" not in found["layout"]
    assert parts["Shortlisting"]["header"][:3] == ["S.No", "Candidate", "Plan"] and parts["Data Feeder"]["layout"]["stages"]

    def put(more):
        return hiring.put(f"/api/fms/systems/{saved()['id']}/setup", headers=H(ADMIN), json={
            "source": "shared", "spreadsheet_id": "sheet-hiring-01", "tab": "Joining", "layout": parts["Joining"]["layout"],
            "more": [{"tab": t, "layout": parts[t]["layout"]} for t in more]})
    assert put(["Joining"]).status_code == 400  # the same tab twice
    assert put(["Shortlisting"]).json()["refresh"]["ok"]
    assert counts() == {"Joining": 30, "Shortlisting": 20} and seen(hiring)["uncounted"] == []
    assert put([]).json()["refresh"]["ok"]  # only one tab, on purpose
    assert counts() == {"Joining": 30} and seen(hiring)["uncounted"] == []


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
