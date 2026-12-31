"""The company's own score tab ("Data Feeder") says in its formulas which tabs it counts; BSM AI counts the same ones.
Made-up sheets and names only; nothing here talks to Google."""
import asyncio
import json
from datetime import date

import pytest
from test_fms_many_tabs import (ADMIN, CALLS, H, JOINING, LAST_YEAR, NAMES, SHORTLIST, counts, env, hiring,  # noqa: F401
                                saved, seen, sheet)

from app import departments as dp, fms_feeder, fms_layout, fms_tabs, mydrive


def feeds(*wanted):
    """A score formula that copies these (tab, Plan column, Actual column)."""
    return "=ARRAYFORMULA({" + ";".join(f'QUERY(\'{t}\'!A3:Z900,"SELECT {a},{b} WHERE NOT({a} IS NULL)")' for t, a, b in wanted) + "})"


def judged(company, **tabs):
    parts = [fms_tabs.part(t.replace("_", " "), v, "Hiring") for t, v in tabs.items()]
    return {p["tab"]: p for p in fms_tabs.judge(parts, company, today=date(2026, 12, 10))}


# ---- which tabs count, with the company's formulas at hand ------------------------------------------

def test_the_tabs_the_company_counts_are_counted_without_asking():
    """The same stages twice, with other jobs: only the company knows. Its formulas say so."""
    both = judged({"FMS": [(2, 3), (4, 5)], "FMS 2025": [(2, 3), (4, 5)]}, FMS=SHORTLIST, FMS_2025=LAST_YEAR)
    assert [(p["pick"], p["ask"]) for p in both.values()] == [(True, ""), (True, "")]
    one = judged({"FMS": [(2, 3), (4, 5)]}, FMS=SHORTLIST, FMS_2025=LAST_YEAR, Joining=JOINING)
    assert [(p["pick"], p["ask"]) for p in one.values()] == [(True, ""), (False, ""), (False, "")]
    assert one["Joining"]["note"] == "the company's own score does not count it"


def test_the_first_tab_is_not_counted_when_the_company_counts_another():
    out = judged({"Joining": [(2, 3)]}, FMS=SHORTLIST, Joining=JOINING)
    assert [(t, p["pick"]) for t, p in out.items()] == [("FMS", False), ("Joining", True)]


def test_a_tab_the_company_counts_and_that_has_no_stages_is_said_beside_the_others():
    p = judged({"FMS": [(2, 3)], "Visits": [(4, 5)]}, FMS=SHORTLIST)["FMS"]
    assert (p["pick"], p["ask"]) == (True, "")
    assert p["note"] == "counted in the company's own score; it also counts the tab Visits, where BSM AI finds no stages"


def test_formulas_that_name_no_tab_with_stages_say_nothing():
    out = judged({"Visits": [(4, 5)]}, FMS=SHORTLIST)
    assert out["FMS"]["pick"] and out["FMS"]["ask"] == "" and "Visits" in out["FMS"]["note"]


def test_a_column_pair_without_a_stage_is_said_and_a_wrong_pair_is_not():
    out = judged({"FMS": [(2, 3), (4, 5), (8, 9)]}, FMS=SHORTLIST)
    assert out["FMS"]["note"] == "counted in the company's own score, also columns I:J, where BSM AI finds no stage" and out["FMS"]["ask"] == ""
    # D:E is the Actual of one stage and the Plan of the next: a slip in the formula, the headings are right
    assert judged({"FMS": [(2, 3), (3, 4)]}, FMS=SHORTLIST)["FMS"]["note"] == "counted in the company's own score"


def test_an_empty_template_with_unnamed_stages_is_not_counted():
    weeks = [["", *["Planned", "Actual"] * 4]]
    p = judged({}, Master=SHORTLIST, Weeks=weeks)["Weeks"]
    assert (p["pick"], p["ask"]) == (False, "") and "no names" in p["note"]


@pytest.mark.parametrize("name", ["Back-14.04.24", "FMS bkp", "FMS backup120225", "Backup FMS", "Copy of FMS"])
def test_more_names_of_copies(name):
    assert "copy" in fms_tabs.by_name(name)


@pytest.mark.parametrize("name", ["Back office", "Feedback 2", "FMS", "Callback 2026"])
def test_names_that_are_not_copies(name):
    assert fms_tabs.by_name(name) == ""


def test_an_older_score_tab_is_not_asked_when_the_present_one_answers():
    tabs = ["Data Feeder1", "Data Feeder", "FMS", "Joining"]
    old, new = [[feeds(("Joining", "C", "D"))]], [[feeds(("FMS", "C", "D"))]]
    assert fms_feeder.company({"Data Feeder1": old, "Data Feeder": new}, tabs) == {"FMS": [(2, 3)]}
    assert fms_feeder.company({"Data Feeder1": old, "Data Feeder": [["=1+1"]]}, tabs) == {"Joining": [(2, 3)]}
    assert fms_feeder.company({}, tabs) == {}


def test_the_score_tab_is_known_by_what_it_holds_too():
    top = [["=today()"], ["FMS/Task", "KRA", "KPI", "Last Week Actual %", "Current Week Planned"], [], ["Planned", "Actual", "Doer"], [46360, 46361, "Asha"]]
    assert fms_feeder.is_score("System score", top) and fms_feeder.is_score("data feeder 2", [])
    assert not fms_feeder.is_score("FMS", SHORTLIST)
    good, close = dp.stage_tabs(["System score", "FMS"], {"System score": top, "FMS": SHORTLIST})
    assert [g["tab"] for g in good] == ["FMS"] and close == {"System score": "it is the company's own score tab."}


def test_formulas_far_down_in_the_score_tab_are_read_too(monkeypatch):
    """Two processes side by side, each with its own block of scores on top: the copied jobs begin in row 17."""
    grid = [[]] * 16 + [["", feeds(("Shortlisting", "C", "D"))]]

    async def call(server, tool, args, timeout):
        return {"ranges": [{"formulas": grid[:int(r.rpartition("Z")[2])]} for r in args["ranges"]]}
    monkeypatch.setattr(dp.mcp_hub, "call", call)
    got = asyncio.run(dp._company_counts({"spreadsheet_id": "x", "source": "shared"}, ["Data Feeder", "Shortlisting"], {}))
    assert got == {"Shortlisting": [(2, 3)]}


# ---- in the app ------------------------------------------------------------------------------------------

@pytest.fixture
def score(hiring, monkeypatch):  # noqa: F811
    """What stands in the score tab's formulas; `score.fail` = Google does not answer."""
    hiring.formulas, hiring.asked = {"Data Feeder": [[feeds(("Shortlisting", "C", "D"), ("Shortlisting", "E", "F"))]]}, []

    async def formulas(s, tabs):
        hiring.asked.append(tabs)
        if hiring.formulas is None:
            raise RuntimeError("Google is busy")
        return {t: hiring.formulas.get(t, []) for t in tabs}
    monkeypatch.setattr(dp, "FORMULAS", formulas)
    return hiring


@pytest.mark.db
def test_only_the_tabs_of_the_companys_score_are_connected(score):
    asyncio.run(dp.connect_all())
    assert counts() == {"Shortlisting": 20} and seen(score)["counted"] == ["Shortlisting"]
    assert score.asked == [["Data Feeder"]]  # the other sheet has no score tab: nothing to ask


@pytest.mark.db
def test_without_an_answer_the_cells_decide_as_before(score):
    score.formulas = None
    asyncio.run(dp.connect_all())
    assert counts() == {"Joining": 30, "Shortlisting": 20}


@pytest.mark.db
def test_many_tabs_that_the_company_does_not_count_are_no_question(score):
    book = {f"Party {i}": sheet([(f"S1 - Work {i}", "Asha")], [([1, f"{n} {i}"], [(i, None)]) for n in NAMES]) for i in range(12)}
    score.books["sheet-hiring-01"] = {**book, "Data Feeder": SHORTLIST}
    score.formulas = {"Data Feeder": [[feeds(("Party 11", "C", "D"))]]}
    p = asyncio.run(dp.propose(saved()["id"]))
    assert p["tab"] == "Party 11" and p["parts"][0]["tab"] == "Party 11" and seen(score)["proposal"]["to_check"] == []


@pytest.mark.db
def test_the_setup_form_ticks_the_companys_tabs(score):
    out = asyncio.run(dp.preview("sheet-hiring-01", "", "shared", ADMIN))
    assert {p["tab"]: p["pick"] for p in out["parts"]} == {"Shortlisting": True, "Joining": False, "Data Feeder": False}
    assert asyncio.run(dp.preview("sheet-hiring-01", "Joining", "shared", ADMIN))["parts"][0]["pick"] is True  # asked for by name


@pytest.mark.db
def test_a_sheet_looked_at_by_an_older_reader_is_looked_at_once_more(score):
    asyncio.run(dp.autodetect_all())
    p = json.loads(saved()["proposal"])
    assert asyncio.run(dp.autodetect_all(only_new=True))["total"] == 0
    p.pop("reader")
    from app import db
    db.execute("UPDATE dept_systems SET proposal=%s WHERE id=%s", (json.dumps(p), saved()["id"]))
    assert asyncio.run(dp.autodetect_all(only_new=True))["total"] == 1
    assert asyncio.run(dp.autodetect_all(only_new=True))["total"] == 0


@pytest.mark.db
def test_a_connected_sheet_gets_what_the_new_reader_finds(score):
    """Its tabs stay as they were; names, doers and stages that the older reader missed come in by themselves, once."""
    from app import db, store
    wide = sheet(CALLS, [([i + 1, n], [(i % 3, i % 3), (i % 3 + 1, None)]) for i, n in enumerate(NAMES)])
    for r in wide:
        r += ["", ""]
    wide[1][-2:] = ["S3_Planned", "S3_Actual"]
    for r in wide[2:]:
        r[-2] = "05/12/2026"
    score.books["sheet-hiring-01"] = {"Shortlisting": wide}
    asyncio.run(dp.connect_all())
    new = json.loads(saved()["layout"])
    assert [s["name"] for s in new["stages"]] == ["S1 - Call", "S2 - Interview", "S3"]

    def before(layout):
        db.execute("UPDATE dept_systems SET layout=%s WHERE id=%s", (json.dumps(layout), saved()["id"]))
        return asyncio.run(dp.refresh_system(saved()["id"]))
    old = {**{k: v for k, v in new.items() if k != "reader"}, "stages": [{**s, "name": f"Stage {i}"} for i, s in enumerate(new["stages"][:2], 1)]}
    old["signature"] = {k: v for k, v in new["signature"].items() if not v.startswith("S3")}
    assert before(old)["ok"] and json.loads(saved()["layout"]) == new and counts() == {"Shortlisting": 30}
    assert "S3" in store.get_skill(dp.skill_id(saved()["id"]))["content"]
    # a stage that the new reader does not find: the saved ones stay, and nobody looks again and again
    odd = {**old, "stages": [*old["stages"], {**old["stages"][0], "plan_col": 0, "name": "By hand"}]}
    assert before(odd)["ok"]
    kept = json.loads(saved()["layout"])
    assert [s["name"] for s in kept["stages"]] == ["Stage 1", "Stage 2", "By hand"] and kept["reader"] == fms_layout.READER


def test_formulas_are_read_from_both_kinds_of_sheets(monkeypatch):
    calls = []

    async def call(server, tool, args, timeout=0):
        calls.append(args["ranges"])
        return {"ranges": [{"values": [["1"]], "raw": [[1]], "formulas": [["=A1"]]} for _ in args["ranges"]]}
    monkeypatch.setattr(dp.mcp_hub, "call", call)
    want = {"Data Feeder": [["=A1"]]}
    assert asyncio.run(dp._formulas({"spreadsheet_id": "SA", "source": "shared"}, ["Data Feeder"])) == want
    assert calls == [["'Data Feeder'!A1:Z40"]]

    def fake(url, params, raw):
        assert params["valueRenderOption"] == "FORMULA" and params["ranges"] == ["'Data Feeder'!A1:Z40"]
        return {"valueRanges": [{"values": [["=A1"]]}]}
    token = mydrive.FAKE.set(fake)
    try:
        assert asyncio.run(dp._formulas({"spreadsheet_id": "sheet-0000000001", "source": "mine", "added_by": ADMIN}, ["Data Feeder"])) == want
    finally:
        mydrive.FAKE.reset(token)
