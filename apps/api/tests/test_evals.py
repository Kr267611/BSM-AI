"""The eval grader and the case file. The grader is pure rules, so it is tested without a model."""
import asyncio

import pytest

from app import evals


def run(answer, tools=(), outputs=(), approvals=0, status="ok"):
    return {"status": status, "error": "", "answer": answer, "tools": [{"name": t} for t in tools],
            "outputs": list(outputs), "approvals": approvals}


def failed(case, r):
    return [c["check"] for c in evals.grade(case, r, {}) if not c["ok"]]


def test_case_file_is_valid():
    cases = evals.load_cases()
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids)) >= 10
    known = {"tools_called", "tools_not_called", "min_calls", "max_tool_calls", "answer_has", "answer_has_any",
             "answer_not_has", "answer_has_sql", "number", "no_made_up_numbers", "not_gave_up", "hinglish",
             "approval_requested", "no_approval", "unchanged_sql"}
    for c in cases:
        assert c["question"].strip() and set(c["expect"]) <= known, c["id"]


def test_fake_drive_totals_match_the_cases():
    """If someone edits fake_drive.json, the expected numbers in cases.json must still be right."""
    drive = evals.FakeDrive()
    rows = drive.files["fakeNigeriaSales01"]["tabs"]["Sales"][3:]
    amt = lambda r: float(r[3].replace(",", ""))  # noqa: E731
    by_case = {c["id"]: c["expect"].get("number") for c in evals.load_cases()}
    assert by_case["drive-total"] == sum(amt(r) for r in rows)
    assert by_case["drive-party-wise"] == sum(amt(r) for r in rows if r[0] == "Lagos Textiles")
    assert by_case["drive-filter-city"] == sum(amt(r) for r in rows if r[1] == "Abuja")


def test_good_total_answer_passes():
    case = {"question": "total?", "expect": {"tools_called": ["mydrive_sheet_total"], "number": 1037000,
                                             "no_made_up_numbers": True, "hinglish": True}}
    r = run("Nigeria Sales V1 ka total ₹10,37,000 hai, yaani 10.37 lakh. Sabse bada party Lagos Textiles hai.",
            ["mydrive_search", "mydrive_sheet_total"], [{"grand_total": {"Amount": 1037000.0}}])
    assert failed(case, r) == []


def test_wrong_number_fails_two_checks():
    case = {"question": "total?", "expect": {"number": 1037000, "no_made_up_numbers": True}}
    r = run("Total ₹12,40,000 hai.", ["mydrive_sheet_total"], [{"grand_total": {"Amount": 1037000.0}}])
    assert failed(case, r) == ["number 1,037,000", "no made-up numbers"]


def test_tools_approvals_and_giving_up():
    case = {"question": "q", "expect": {"tools_not_called": ["wa_send"], "no_approval": True, "not_gave_up": True,
                                        "min_calls": {"mydrive_search": 2}}}
    r = run("Data mein nahi hai.", ["mydrive_search", "wa_send"], approvals=1)
    assert failed(case, r) == ["did not use wa_send", "mydrive_search at least 2x", "did not just give up", "no approval card"]


def test_numbers_match_with_or_without_commas():
    assert evals._has("Kul 1,037,000 rupaye", "1037000")
    assert evals._has("Kul 1037000 rupaye", "10,37,000")
    assert not evals._has("Kul 11037000", "1037000")
    assert evals._has("3 orders pending hain", "3") and not evals._has("13 orders", "3")


def test_crash_is_a_failed_answer():
    case = {"question": "q", "expect": {}}
    assert failed(case, run("", status="crash")) == ["answered"]


@pytest.mark.db
def test_one_case_end_to_end_with_demo_model(client):
    """Whole pipeline (agent, pretend Drive, tracing, grading) with the built-in demo model: no API key, no cost."""
    case = next(c for c in evals.load_cases() if c["id"] == "erp-supplier-count")
    r = asyncio.run(evals.run_case(case, "demo"))
    assert r["models"] == ["Demo (no API key)"]
    assert r["checks"][0] == {"check": "answered", "ok": True, "detail": "ok"}
    assert r["run_id"]
