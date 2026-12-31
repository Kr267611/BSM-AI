"""Reading the company's system list ("System Creation FMS" -> System Details) out of a sheet grid with links.
Sample names and links only."""

from app import fms_master as fm


def c(text, *links):
    return {"text": text, "links": list(links)}


SHEET = "https://docs.google.com/spreadsheets/d/{}/edit#gid=0"
LOOKER = "https://lookerstudio.google.com/reporting/abc"
GRID = [
    [c("Running"), c("3"), c("Archived/Close/Hold"), c("2")],
    [],
    [c("Sr"), c("System Name"), c("Department"), c("Current Status"), c("Format"), c("PC"), c("PS"), c("Owner"),
     c("System File Name"), c("Dashboard Link")],
    [c("1"), c("Sample Order FMS"), c("Production"), c("Roll out"), c("FMS"), c("Asha"), c("Mohan"), c("Ravi"),
     c("Order FMS file", SHEET.format("sheet-order-0001")), c("Dashboard", LOOKER)],
    [c("2"), c("Sample Checklist"), c("Production "), c("roll-out"), c("Checklist"), c(""), c(""), c(""),
     c("Checklist file", SHEET.format("sheet-check-0002")), c("")],
    [c("3"), c("Sample Looker"), c("Marketing + Sales"), c("Roll out"), c("Other"), c("Asha"), c(""), c(""),
     c("", ), c("Looker", LOOKER)],
    [c("4"), c("Old Sample FMS"), c("Production"), c("Hold"), c("FMS"), c(""), c(""), c(""),
     c("Old file", SHEET.format("sheet-old-00003")), c("")],
    [c("5"), c("New Idea"), c(""), c("Creation Stage"), c(""), c(""), c(""), c(""), c("No link"), c("")],
    [c(""), c(""), c(""), c(""), c(""), c(""), c(""), c(""), c(""), c("")],
    [c("7"), c("Sample Order FMS"), c("Production"), c("Roll out"), c("FMS"), c(""), c(""), c(""), c(""), c("")],
]


def test_reads_header_and_systems():
    out = fm.read(GRID)
    assert out["header_row"] == 3
    names = [s["name"] for s in out["systems"]]
    assert names == ["Sample Order FMS", "Sample Checklist", "Sample Looker", "Old Sample FMS", "New Idea"]
    first = out["systems"][0]
    assert first == {
        "row": 4, "name": "Sample Order FMS", "department": "Production", "status": "Roll out", "format": "FMS",
        "pc": "Asha", "hod": "Mohan", "owner": "Ravi",
        "links": [{"kind": "Sheet", "url": SHEET.format("sheet-order-0001")}, {"kind": "Looker", "url": LOOKER}],
        "spreadsheet_id": "sheet-order-0001", "scored": False,
    }


def test_cleans_department_and_status():
    s = {x["name"]: x for x in fm.read(GRID)["systems"]}
    assert s["Sample Checklist"]["department"] == "Production"
    assert s["Sample Checklist"]["status"] == "Roll out"
    assert s["New Idea"]["department"] == fm.NO_DEPARTMENT
    assert s["New Idea"]["status"] == "Creation Stage"
    assert s["New Idea"]["links"] == [] and s["New Idea"]["spreadsheet_id"] == ""


def test_non_sheet_format_has_no_sheet_id():
    s = {x["name"]: x for x in fm.read(GRID)["systems"]}
    assert s["Sample Looker"]["spreadsheet_id"] == ""
    assert s["Sample Looker"]["links"] == [{"kind": "Looker", "url": LOOKER}]


def test_repeated_name_in_same_department_is_skipped():
    out = fm.read(GRID)
    assert out["skipped"] == [{"row": 10, "name": "Sample Order FMS", "reason": "Already listed above in row 4"}]


def test_no_header_raises():
    import pytest
    with pytest.raises(ValueError, match="System Name"):
        fm.read([[c("a"), c("b")], [c("c")]])


def test_link_kinds():
    assert fm.link_kind("https://docs.google.com/spreadsheets/d/x/edit") == "Sheet"
    assert fm.link_kind("https://datastudio.google.com/u/0/reporting/x") == "Looker"
    assert fm.link_kind("https://www.appsheet.com/start/abc") == "AppSheet"
    assert fm.link_kind("https://docs.google.com/forms/d/e/x/viewform") == "Form"
    assert fm.link_kind("https://forms.gle/abc") == "Form"
    assert fm.link_kind("https://sites.google.com/view/x") == "Site"
    assert fm.link_kind("https://drive.google.com/file/d/x") == "Link"


def test_status_groups():
    assert fm.status_group("Roll out") == "roll_out"
    assert fm.status_group("Alignment Stage") == "alignment"
    assert fm.status_group("Creation Stage") == "alignment"
    assert fm.status_group("Planned") == "alignment"
    assert fm.status_group("Hold") == "hold"
    assert fm.status_group("Closed") == "closed"
    assert fm.status_group("Close") == "closed"
    assert fm.status_group("Archived") == "closed"
    assert fm.status_group("") == "none"


def test_summary_per_department():
    out = fm.summary(fm.read(GRID)["systems"])
    assert out[0] == {"department": "Production", "total": 3, "roll_out": 2, "alignment": 0, "hold": 1,
                      "closed": 0, "none": 0}
    assert out[-1]["department"] == fm.NO_DEPARTMENT  # blank department always last
    assert out[-1]["alignment"] == 1


def test_cells_from_google_grid_data():
    """Links can sit in a cell's hyperlink, in rich text runs, or in smart chips."""
    rows = [
        {"values": [{"formattedValue": "A", "hyperlink": "https://a.example"},
                    {"formattedValue": "B and C", "textFormatRuns": [
                        {"format": {}}, {"startIndex": 0, "format": {"link": {"uri": "https://b.example"}}},
                        {"startIndex": 6, "format": {"link": {"uri": "https://c.example"}}}]},
                    {"formattedValue": "@file", "chipRuns": [{"chip": {"richLinkProperties": {"uri": "https://d.example"}}}]},
                    {}]},
        {},
    ]
    assert fm.cells_from_grid_data(rows) == [
        [c("A", "https://a.example"), c("B and C", "https://b.example", "https://c.example"),
         c("@file", "https://d.example"), c("")],
        [],
    ]


def score(sheet, cell="H4", tab="Data Feeder", text="-8.33"):
    """A score cell of the list: the company takes it from the system's own score tab."""
    return {**c(text), "formula": f'=IMPORTRANGE("{SHEET.format(sheet)}", "{tab}!{cell}")'}


def listed(*cells, fmt="Checklist"):
    head = [c("System Name"), c("Department"), c("Format"), c("File"), c("Not done"), c("Not on time"), c("Total")]
    return fm.read([head, [c("Sample Checklist"), c("Accounts"), c(fmt), *cells]])["systems"][0]


def test_the_sheet_that_the_companys_score_reads_is_the_systems_sheet():
    """The link in the list is often still the old, closed file."""
    s = listed(c("Checklist v6.1", SHEET.format("sheet-closed-61")), score("sheet-in-use-62"), score("sheet-in-use-62", "H5"))
    assert (s["spreadsheet_id"], s["scored"]) == ("sheet-in-use-62", True)
    assert [fm.sheet_id(x["url"]) for x in s["links"]] == ["sheet-in-use-62", "sheet-closed-61"]
    two = listed(c("FMS, FMS v1", SHEET.format("sheet-closed-01"), SHEET.format("sheet-in-use-02")), score("sheet-in-use-02"))
    assert two["spreadsheet_id"] == "sheet-in-use-02"
    assert [fm.sheet_id(x["url"]) for x in two["links"]] == ["sheet-in-use-02", "sheet-closed-01"]


def test_only_a_score_tab_names_the_sheet():
    link = c("Checklist", SHEET.format("sheet-in-use-62"))
    s = listed(link, score("sheet-of-holidays", tab="Holidays"), {**c("5"), "formula": "=B2-C2"})
    assert (s["spreadsheet_id"], s["scored"], len(s["links"])) == ("sheet-in-use-62", False, 1)
    assert listed(link, score("sheet-other-0001"), fmt="Other")["spreadsheet_id"] == ""  # not scored
    assert listed(c(""), score("sheet-in-use-62", tab="'Data Feeder1'"))["spreadsheet_id"] == "sheet-in-use-62"
    raw = {**c("5"), "formula": '=IFERROR(importrange( "sheet-by-its-id-0123456789" ; "DATA FEEDER!F4"),0)'}
    assert listed(link, raw)["spreadsheet_id"] == "sheet-by-its-id-0123456789"


def test_when_the_score_cells_read_two_sheets_the_one_most_of_them_read_counts():
    s = listed(c(""), score("sheet-old-00001"), score("sheet-in-use-62", "H5"), score("sheet-in-use-62", "F4"))
    assert s["spreadsheet_id"] == "sheet-in-use-62"


ROW = {"values": [{"formattedValue": "-8.33", "userEnteredValue": {"formulaValue": '=IMPORTRANGE("sheet-in-use-62","Data Feeder!H4")'}},
                  {"formattedValue": "5", "userEnteredValue": {"formulaValue": "=A1+1"}}, {"formattedValue": "x", "userEnteredValue": {"stringValue": "x"}}]}
CELLS = [{**c("-8.33"), "formula": '=IMPORTRANGE("sheet-in-use-62","Data Feeder!H4")'}, c("5"), c("x")]


def test_both_ways_to_read_the_list_keep_the_score_formulas(monkeypatch):
    from app import mydrive
    from mcp_servers import gdrive
    assert fm.cells_from_grid_data([ROW]) == [CELLS]
    asked = []

    def get(url, params):
        asked.append(params["fields"])
        return {"sheets": [{"properties": {"title": "System Details"}, "data": [{"rowData": [ROW]}]}]}
    monkeypatch.setattr(mydrive, "_file_id", lambda x: x)
    monkeypatch.setattr(mydrive, "_get", get)
    assert mydrive._sheet_cells("list", "System Details") == [CELLS] and "userEnteredValue(formulaValue)" in asked[-1]

    class Folder:
        grid_data = staticmethod(lambda sid, tab: [ROW])
        sheet_meta = staticmethod(lambda sid: {"tabs": [{"tab": "System Details"}]})
    monkeypatch.setattr(gdrive, "B", Folder)
    monkeypatch.setattr(gdrive, "_file", lambda sid, kind: {"name": "List", "id": sid})
    assert gdrive.sheet_links("list")["rows"] == [CELLS]


def test_plain_text_url_counts_as_link():
    grid = [[c("System Name"), c("Department"), c("Link")],
            [c("X"), c("Admin"), c("https://docs.google.com/spreadsheets/d/plain-sheet-01/edit")]]
    s = fm.read(grid)["systems"][0]
    assert s["links"] == [{"kind": "Sheet", "url": "https://docs.google.com/spreadsheets/d/plain-sheet-01/edit"}]
    assert s["spreadsheet_id"] == ""  # format is blank: not an FMS or checklist, so it stays a link
