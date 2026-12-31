"""The employee list and who a doer of the FMS sheets is in it: pure, with sample people."""
import io

import pytest

from app import fms_employees as fe

HEAD = ["CODE", "FullName", "Division", "SubDepartment", "Designation", "BirthDate", "Mobile1", "Mobile2", "Joining Date"]


def person(code, name, team, post="ASSISTANT", division="STAFF"):
    return fe.Employee(code=code, name=name, team=team, division=division, designation=post, phone="")


PEOPLE = [
    person("1", "RAMESH MOHAN SHAH", "ACCOUNT", "ACCOUNTANT"),
    person("2", "ASHA MOHAN DESAI", "M.I.S"),
    person("3", "ASHA GOPAL", "HOUSE KEEPING", "HELPER", "HOUSE KEEPING"),
    person("4", "SURESHBHAI VITHAL PATEL", "SURESH MASTER", "PRINTING MASTER", "MASTER STAFF"),
    person("5", "SURESH LAL", "MAINTENANCE DYEING", "FITTER", "MAINTENANCE"),
    person("6", "MEENA RAVI JOSHI", "MANAGEMENT", "DIRECTOR", "MANAGEMENT"),
    person("7", "RAVI SHANKAR OJHA", "DYEING", "INCHARGE"),
    person("8", "KAMLESH RAO", "DYEING"),
    person("9", "JATIN NAIR", "DYEING"),
    person("10", "GEETA SINGH", "DYEING"),
    person("11", "VIJAY RAM", "M.I.S"),
    person("12", "VIJAY SHANKAR", "M.I.S"),
]
DEPTS = {"acc": "Account", "mis": "MIS", "prod": "Production", "mnt": "Maintainance", "mkt": "Marketing + Sales"}


def found(*doers, told=None, people=PEOPLE):
    """{(department, name): Found} for (department, name) or (department, name, jobs)."""
    given = [fe.Doer(d[0], d[1], d[2] if len(d) > 2 else 1, (told or {}).get((d[0], d[1]))) for d in doers]
    return {(d.department, d.name): f for d, f in zip(given, fe.match(given, DEPTS, people))}


# ---- the file -----------------------------------------------------------------------------------

def test_the_columns_are_found_by_their_headings():
    rows = [["Employee master"], [], HEAD,
            [12.0, " ASHA  MOHAN  DESAI ", "STAFF", "M.I.S", "ASSISTANT", "01/01/1990", "9000000001", None, "02/02/2020"],
            ["534-A", "RAVI OJHA", "STAFF", "DYEING", "INCHARGE", None, None, "90000 00002", None]]
    out = fe.read(rows)
    assert out["problems"] == []
    assert out["employees"] == [fe.Employee("12", "ASHA MOHAN DESAI", "M.I.S", "STAFF", "ASSISTANT", "919000000001"),
                                fe.Employee("534-A", "RAVI OJHA", "DYEING", "STAFF", "INCHARGE", "919000000002")]


def test_other_headings_and_order_work_too():
    out = fe.read([["Name", "Department", "Employee ID"], ["Asha Desai", "MIS", "E7"]])
    assert out["employees"] == [fe.Employee("E7", "Asha Desai", "MIS", "", "", "")]


def test_a_bad_line_is_named_and_the_others_stay():
    out = fe.read([HEAD, [1, "ASHA", "", "", "", "", "12345"], [1, "RAVI"], ["", "MEENA"], [4, ""], [], [5, "GEETA"]])
    assert [e.code for e in out["employees"]] == ["1", "5"] and out["employees"][0].phone == ""
    assert [(p["line"], p["name"]) for p in out["problems"]] == [(2, "ASHA"), (3, "RAVI"), (4, "MEENA"), (5, "")]
    assert "already" in out["problems"][1]["reason"]


@pytest.mark.parametrize("rows", [[], [["a", "b"], [1, 2]], [HEAD]])
def test_a_file_without_employees_is_refused(rows):
    with pytest.raises(ValueError):
        fe.read(rows)


def _xlsx(*sheets):
    import openpyxl
    book = openpyxl.Workbook()
    book.remove(book.active)
    for name, rows in sheets:
        tab = book.create_sheet(name)
        for r in rows:
            tab.append(r)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_excel_and_csv_files():
    rows = [HEAD, [7, "ASHA DESAI", "STAFF", "M.I.S"]]
    assert fe.read_file("Master.XLSX", _xlsx(("Notes", [["nothing here"]]), ("Employee", rows)))["employees"][0].code == "7"
    assert fe.read_file("m.csv", "﻿CODE,FullName\n7,Asha Desai\n".encode())["employees"][0].name == "Asha Desai"
    for name, data in (("m.xlsx", b"not a workbook"), ("m.xls", b"x"), ("m.pdf", b"x"), ("m.xlsx", b"x" * (fe.MAX_BYTES + 1))):
        with pytest.raises(ValueError):
            fe.read_file(name, data)


def test_a_workbook_that_unpacks_to_a_huge_size_is_refused(monkeypatch):
    monkeypatch.setattr(fe, "MAX_UNPACKED", 1000)
    with pytest.raises(ValueError, match="too large"):
        fe.read_file("m.xlsx", _xlsx(("Employee", [HEAD, [7, "ASHA DESAI"]])))


# ---- what a name in a sheet says ---------------------------------------------------------------

@pytest.mark.parametrize("one, other", [("RAMESHBHAI", "Ramesh Bhai"), ("Ramesh Sir", "ramesh ji"), ("Phoolchand", "Fulchand Bhai"),
                                        ("Balveer bhai", "Balvir"), ("BACHU", "Bachhu"), ("PC - Ramesh", "Ramesh"),
                                        ("Accountable Person ( RAMESH BHAI )", "Ramesh"),
                                        ("Responsible Person RAMESH (Done By Security)", "ramesh"), ("LMN - Ramesh", "Ramesh"),
                                        ("PC_Asha Madam", "Asha"), ("Asha, ", "Asha")])
def test_ways_to_write_one_person(one, other):
    assert fe.called(one).kind == fe.PERSON and fe.called(one) == fe.called(other)


def test_the_department_beside_a_name_is_not_part_of_it():
    assert fe.called("RAMESH MAINT,", ["Maintainance"]) == fe.called("Ramesh")
    assert fe.called("Accounts Department (Ramesh Sir)", ["Account"]) == fe.called("Ramesh")
    assert fe.called("HR HEAD (RAMESH)", ["HR"]) == fe.called("Ramesh")
    assert fe.called("Maintainance Team- Ramesh", ["Admin", "Maintainance"]).kind == fe.PERSON


def test_another_department_beside_a_name_says_who_is_meant():
    """In MDO "Ramesh (Accounts)" is the Ramesh of the accounts, who may be another one than MDO's own Ramesh."""
    one = fe.called("Ramesh Bhai (Accounts)", ["MDO"])
    assert one != fe.called("Ramesh", ["MDO"]) and one == fe.called("RAMESH (ACCOUNTANT)", ["MDO"])


@pytest.mark.parametrize("one, other", [("Nitin", "Nitin2"), ("Ramesh", "Ramesh Shah"), ("Asha", "Ashok"), ("Suresh Bhai", "Suresh Master")])
def test_names_that_may_be_two_people_stay_two(one, other):
    assert fe.called(one) != fe.called(other)


@pytest.mark.parametrize("text", ["HOD", "PC", "CRM", "Process Coordinator (PC)", "Account Team", "Accounts Department", "Responsible Master",
                                  "Recruiter", "Security", "Unassigned", "all", "Doer", "Requestor", "GM", "4.0", "Market Team / Accountable Person", "-"])
def test_a_role_is_not_a_person(text):
    assert fe.called(text).kind == fe.ROLE


@pytest.mark.parametrize("text", ["Asha / Ramesh", "Asha & Ramesh", "Asha Sir + Ramesh Sir", "Asha Or Ramesh", "Asha and Ramesh", "HR HEAD/ASHA",
                                  "Asha Sir - Done by Meena", "Asha / Master", "PC-2 SUPERVISOR(ASHA/RAMESH) REPORT"])
def test_two_in_one_cell_are_never_one_person(text):
    assert fe.called(text).kind == fe.SEVERAL


# ---- which employee ----------------------------------------------------------------------------

def test_a_name_that_is_one_employee_of_the_department():
    out = found(("acc", "Ramesh Bhai"), ("mis", "ASHA"), ("mnt", "Suresh"))
    assert [f.code for f in out.values()] == ["1", "2", "5"]


def test_the_only_one_with_a_name_is_not_enough():
    """"Meena Sir" of Production may be someone who is not in the list: the one Meena there is in another department."""
    f = found(("prod", "Meena"))["prod", "Meena"]
    assert f.code == "" and f.options == ["6"]


def test_two_of_that_name_in_the_department_are_not_guessed():
    f = found(("mis", "Vijay"))["mis", "Vijay"]
    assert f.code == "" and f.options == ["11", "12"]
    assert found(("mis", "Vijay Shankar"))["mis", "Vijay Shankar"].code == "12"


def test_a_name_known_in_one_department_is_known_in_the_others():
    out = found(("acc", "Ramesh"), ("mkt", "Ramesh Bhai"), ("mis", "Asha"), ("mkt", "Asha"))
    assert out["mkt", "Ramesh Bhai"].code == "1"
    assert out["mkt", "Asha"].code == "" and out["mkt", "Asha"].options == ["2", "3"]  # two Ashas in the company: the known one first


def test_a_master_is_known_by_the_title():
    out = found(("prod", "SURESH MASTER"), ("prod", "RAVI MASTER"), ("mnt", "Suresh Bhai"))
    assert [f.code for f in out.values()] == ["4", "", "5"]
    assert out["prod", "RAVI MASTER"].options == ["7"]


def test_a_team_named_beside_a_name_decides():
    more = PEOPLE + [person("13", "RAMESH DAS", "EXPORT"), person("14", "ASHA RANI", "MAINTENANCE STORE")]
    out = found(("mis", "Ramesh (Accounts)"), ("mkt", "Accounts - Ramesh"), ("mkt", "Store : Asha"), ("mkt", "Asha"), people=more)
    assert [f.code for f in out.values()] == ["1", "1", "14", ""]


def test_a_first_name_is_not_enough_beside_a_longer_one():
    """"Vijay" and "Vijay Das" in one department are two people, and only one Vijay may be in the list."""
    some = [e for e in PEOPLE if e.code != "12"]
    assert found(("mis", "Vijay"), people=some)["mis", "Vijay"].code == "11"
    out = found(("mis", "Vijay"), ("mis", "Vijay Das"), people=some)
    assert [(f.code, f.options) for f in out.values()] == [("", ["11"]), ("", ["11"])]
    assert [f.code for f in found(("mis", "Vijay"), ("mis", "Vijay Ram"), people=some).values()] == ["11", "11"]  # the longer name is the same one
    out = found(("mis", "Vijay"), ("mkt", "Vijay"), ("mkt", "Vijay Das"), ("mkt", "Suresh Master"), ("mkt", "Suresh Rana"), people=some)
    assert [f.code for f in out.values()] == ["11", "", "", "4", ""]  # the title tells the master from the other Suresh


def test_a_surname_spelled_nearly_the_same_fits():
    assert found(("mis", "Asha Desia"))["mis", "Asha Desia"].code == "2"


def test_the_teams_of_a_department_are_learned_from_its_doers():
    """No team is called Production; three of its doers can only be people of the dyeing team."""
    some = [("prod", n) for n in ("Kamlesh", "Jatin Bhai", "Geeta")]
    ravi = PEOPLE + [person("13", "RAVI DAS", "HOUSE KEEPING", "HELPER")]
    assert found(("prod", "Ravi"), *some, people=ravi)["prod", "Ravi"].code == "7"
    assert found(("prod", "Ravi"), *some[:2], people=ravi)["prod", "Ravi"].code == ""


def test_a_persons_answer_holds_and_covers_the_same_name():
    out = found(("prod", "Meena Madam"), ("prod", "MEENA"), ("mis", "Asha"), ("prod", "HOD"),
                told={("prod", "MEENA"): "6", ("mis", "Asha"): "", ("prod", "HOD"): "7"})
    assert out["prod", "MEENA"].code == out["prod", "Meena Madam"].code == "6"
    assert out["mis", "Asha"].code == ""  # a person said it is nobody of the list
    assert out["prod", "HOD"].code == "7"


def test_roles_and_pairs_get_no_employee():
    out = found(("acc", "Account Team"), ("acc", "Ramesh / Asha"))
    assert [(f.code, f.kind) for f in out.values()] == [("", fe.ROLE), ("", fe.SEVERAL)]
    assert out["acc", "Ramesh / Asha"].options == ["1", "2", "3"]
    assert found(("mis", "Vijay / Asha"))["mis", "Vijay / Asha"].options == ["11", "2", "12", "3"]  # of each, the likeliest first


def test_a_name_spelled_nearly_the_same_is_only_suggested():
    f = found(("prod", "Kamlseh"))["prod", "Kamlseh"]
    assert (f.code, f.options) == ("", ["8"])
    assert found(("prod", "Zubin"))["prod", "Zubin"].options == []


# ---- one person, one name ----------------------------------------------------------------------

def shown(*doers, before=None):
    """{name in the sheet: name that is shown} for (name, jobs, employee code)."""
    return fe.names([fe.Doer("d", n, jobs, code) for n, jobs, code in doers], {e.code: e for e in PEOPLE}, before or {})


def test_every_way_to_write_a_person_gets_the_most_used_name():
    assert shown(("Ramesh Bhai", 9, "1"), ("RAMESHBHAI", 4, "1"), ("Asha", 5, "2")) == {
        "Ramesh Bhai": "Ramesh Bhai", "RAMESHBHAI": "Ramesh Bhai", "Asha": "Asha"}


def test_without_an_employee_only_the_same_name_is_joined():
    assert shown(("KP", 9, ""), ("Kp BHai", 4, ""), ("Nitin", 5, ""), ("Nitin2", 6, "")) == {
        "KP": "KP", "Kp BHai": "KP", "Nitin": "Nitin", "Nitin2": "Nitin2"}


def test_two_people_of_one_name_are_not_joined():
    assert shown(("Vijay", 9, "11"), ("Vijay Bhai", 4, "12")) == {"Vijay": "Vijay", "Vijay Bhai": "Vijay Bhai"}


def test_a_name_that_was_shown_stays():
    doers = (("Ramesh Bhai", 4, "1"), ("RAMESHBHAI", 9, "1"))
    assert set(shown(*doers, before={"Ramesh Bhai": "Ramesh Bhai"}).values()) == {"Ramesh Bhai"}


def test_a_role_that_is_a_person_gets_the_persons_name():
    assert shown(("HOD", 9, "7")) == {"HOD": "Ravi Shankar Ojha"}
    assert shown(("PC - Asha", 9, "2"), ("Asha", 1, "2")) == {"PC - Asha": "Asha", "Asha": "Asha"}
    assert shown(("Asha / Ramesh", 9, ""), ("PC", 3, "")) == {"Asha / Ramesh": "Asha / Ramesh", "PC": "PC"}


def test_a_person_told_apart_stays_apart():
    doers = [fe.Doer("mis", "Asha", 9), fe.Doer("mis", "Asha Madam", 2, None, True)]
    assert [f.code for f in fe.match(doers, DEPTS, PEOPLE)] == ["2", ""]
    assert fe.names(doers, {}, {}) == {"Asha": "Asha", "Asha Madam": "Asha Madam"}


def test_a_doer_that_had_no_other_name_keeps_its_own():
    assert fe.names([fe.Doer("mis", "Asha Madam", 2)], {}, {"Asha Madam": ""}) == {"Asha Madam": "Asha Madam"}
    assert fe.names([fe.Doer("mis", "HOD", 2)], {}, {"HOD": ""}) == {"HOD": "HOD"}
