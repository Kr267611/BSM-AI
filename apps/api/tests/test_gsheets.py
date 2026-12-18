"""New Google Sheets in the user's own Drive, CSV export. Google is faked: nothing leaves the machine."""

import json
from datetime import date

import pytest

from app import google_login, gsheets

USER = "deepak@bhaskarsilkmills.in"
URL = "https://docs.google.com/spreadsheets/d/SHEET1/edit"


@pytest.fixture
def google(monkeypatch):
    calls = []

    def fake(email, method, url, *, json=None, data=None, headers=None):
        calls.append({"email": email, "method": method, "url": url, "json": json, "data": data, "headers": headers})
        if url.endswith("/spreadsheets"):
            return {"spreadsheetId": "SHEET1", "spreadsheetUrl": URL,
                    "sheets": [{"properties": {"sheetId": 100 + i, "title": s["properties"]["title"]}}
                               for i, s in enumerate(json["sheets"])]}
        if "upload/drive" in url:
            return {"id": "SHEET2", "name": "Report", "webViewLink": "https://docs.google.com/spreadsheets/d/SHEET2/edit"}
        return {}

    monkeypatch.setattr(gsheets, "_http", fake)
    monkeypatch.setattr(google_login, "can_create_files", lambda email: True)
    monkeypatch.setattr(gsheets, "_record", lambda *a, **k: None)
    return calls


def batch(calls):
    """All batchUpdate requests, in order, as one body."""
    return {"requests": [r for c in calls if c["url"].endswith(":batchUpdate") for r in c["json"]["requests"]]}


# ---- CSV --------------------------------------------------------------------------------

def test_csv_has_bom_and_hindi():
    out = gsheets.csv_bytes(["Party", "Amount", "Date"], [["राम ट्रेडर्स ₹", 1500.5, date(2026, 12, 15)]])
    assert out.startswith(b"\xef\xbb\xbf")
    text = out.decode("utf-8-sig")
    assert "राम ट्रेडर्स ₹" in text
    assert text.splitlines()[1].endswith(",1500.5,15-12-2026")


def test_text_that_looks_like_formula_stays_text():
    assert gsheets.cell("=ABC") == {"stringValue": "=ABC"}
    assert gsheets.cell(-5) == {"numberValue": -5}
    assert gsheets.cell(None) == {}
    text = gsheets.csv_bytes(["Party"], [["=ABC"], ["@x"], ["-y"], [-7]]).decode("utf-8-sig").splitlines()
    assert text[1:] == ["'=ABC", "'@x", "'-y", "-7"]


def test_dates_become_sheet_dates():
    assert gsheets.cell(date(1899, 12, 31)) == {"numberValue": 1}


def test_guess_format():
    assert gsheets.guess_format("balance_amount", [1, 2]) == "rupee"
    assert gsheets.guess_format("Qty", [1, 2]) == "number"
    assert gsheets.guess_format("bill_date", [date(2026, 1, 1)]) == "date"
    assert gsheets.guess_format("party", ["A"]) == "text"
    assert gsheets.guess_format("party", ["A", 2]) == "text"


# ---- new sheet --------------------------------------------------------------------------

def test_create_builds_formatted_sheet(google):
    out = gsheets.create(USER, "Outstanding", [{"name": "Dec", "columns": ["Party", "Balance"], "rows": [["A", 10]]}])
    assert out["url"] == URL and out["title"] == "Outstanding"
    assert out["tabs"] == [{"name": "Dec", "rows": 1, "truncated": False}]
    made = next(c["json"] for c in google if c["url"].endswith("/spreadsheets"))
    assert made["properties"]["title"] == "Outstanding"
    assert made["sheets"][0]["properties"]["gridProperties"]["frozenRowCount"] == 1
    body = json.dumps(batch(google), ensure_ascii=False)
    assert "setBasicFilter" in body and "autoResizeDimensions" in body
    assert '"bold": true' in body
    assert gsheets.RUPEE in body
    assert all(c["email"] == USER for c in google)


def test_new_sheet_sends_no_locale_google_rejects(google):
    # Google answered 'Unsupported locale: en_IN' and refused the sheet; leave it to the account's own setting.
    # Rupee, lakh commas and dd-mm-yyyy come from the cell formats, not the locale.
    gsheets.create(USER, "Wiki", [{"name": "A", "columns": ["x"], "rows": [["1"]]}])
    made = next(c["json"] for c in google if c["url"].endswith("/spreadsheets"))
    assert "locale" not in made["properties"]


def test_formulas_and_limits(google):
    gsheets.create(USER, "Bill", [{"name": "Items", "columns": ["Qty", "Rate", "Amount"],
                                   "rows": [[1, 10, None], [2, 20, None], [3, 30, None]],
                                   "formulas": [{"cell": "C2", "formula": "=A2*B2", "fill_down": True}]}])
    body = json.dumps(batch(google))
    assert body.count("formulaValue") == 3 and "=A4*B4" in body
    with pytest.raises(gsheets.SheetError):
        gsheets.build_tabs([{"name": f"T{i}", "columns": ["a"], "rows": []} for i in range(11)])
    with pytest.raises(gsheets.SheetError):
        gsheets.build_tabs([{"name": "T", "sql": "select 1", "columns": ["a"], "rows": [[1]]}])
    with pytest.raises(gsheets.SheetError):
        gsheets.build_tabs([{"name": "T", "columns": ["a"], "rows": [[1]],
                             "formulas": [{"cell": "Z0", "formula": "=1"}]}])


def test_missing_scope_asks_to_login_again(google, monkeypatch):
    monkeypatch.setattr(google_login, "can_create_files", lambda email: False)
    with pytest.raises(gsheets.SheetError, match="sign in with Google again"):
        gsheets.create(USER, "X", [{"name": "T", "columns": ["a"], "rows": [[1]]}])


def test_google_403_asks_to_login_again(monkeypatch):
    class R:
        status_code = 403
        text = "insufficientPermissions"

    monkeypatch.setattr(google_login, "access_token", lambda email: "tok")
    monkeypatch.setattr(gsheets.requests, "request", lambda *a, **k: R())
    with pytest.raises(gsheets.SheetError, match="sign in with Google again"):
        gsheets._http(USER, "POST", gsheets.SHEETS, json={})


def test_from_file_converts_excel(google):
    out = gsheets.from_file(USER, b"PK..", "Outstanding.xlsx",
                            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    assert out["url"].endswith("SHEET2/edit") and out["title"] == "Outstanding"
    up = next(c for c in google if "upload/drive" in c["url"])
    assert "uploadType=multipart" in up["url"]
    assert b"application/vnd.google-apps.spreadsheet" in up["data"]


@pytest.mark.db
def test_sql_tab_capped_at_limit(monkeypatch):
    monkeypatch.setattr(gsheets, "ROW_LIMIT", 3)
    tabs = gsheets.build_tabs([{"name": "Nums", "sql": "SELECT g AS n FROM generate_series(1, 5) g"}])
    assert tabs[0]["columns"] == ["n"] and len(tabs[0]["rows"]) == 3 and tabs[0]["truncated"] is True


def test_google_400_says_what_google_disliked(monkeypatch):
    class R:
        status_code = 400
        text = '{"error": {"code": 400, "message": "Invalid requests[1].setBasicFilter: bad range"}}'

        def json(self):
            return json.loads(self.text)

    monkeypatch.setattr(google_login, "access_token", lambda email: "tok")
    monkeypatch.setattr(gsheets.requests, "request", lambda *a, **k: R())
    with pytest.raises(gsheets.SheetError, match=r"Invalid requests\[1\]\.setBasicFilter: bad range"):
        gsheets._http(USER, "POST", gsheets.SHEETS, json={})


def test_half_made_sheet_goes_to_trash(google, monkeypatch):
    real = gsheets._http

    def failing(email, method, url, **kw):
        out = real(email, method, url, **kw)
        if url.endswith(":batchUpdate"):
            raise gsheets.SheetError("Google ne mana kiya (400): bad")
        return out

    monkeypatch.setattr(gsheets, "_http", failing)
    with pytest.raises(gsheets.SheetError, match="bad"):
        gsheets.create(USER, "X", [{"name": "T", "columns": ["a"], "rows": [[1]]}])
    trash = [c for c in google if c["method"] == "PATCH"]
    assert trash and trash[0]["url"].endswith("/files/SHEET1") and trash[0]["json"] == {"trashed": True}


def test_api_switched_off_in_google_cloud_is_said_plainly(monkeypatch):
    class R:
        status_code = 403
        text = ('{"error": {"code": 403, "status": "PERMISSION_DENIED", "message": "Google Sheets API has not been '
                'used in project 123 before or it is disabled.", "details": [{"reason": "SERVICE_DISABLED"}]}}')

        def json(self):
            return json.loads(self.text)

    monkeypatch.setattr(google_login, "access_token", lambda email: "tok")
    monkeypatch.setattr(gsheets.requests, "request", lambda *a, **k: R())
    with pytest.raises(gsheets.SheetError, match="Google Cloud") as e:
        gsheets._http(USER, "POST", gsheets.SHEETS, json={})
    assert "dobara Google se login" not in str(e.value)
