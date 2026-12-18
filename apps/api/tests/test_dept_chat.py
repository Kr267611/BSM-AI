"""Department scores in chat: only admins may read the dept_ tables through the SQL tools."""
from pathlib import Path

import pytest

from app import departments, google_login, orchestrator, tools
from app.errors import ToolInputError

ADMIN = "boss@bhaskarsilkmills.in"
USER = "ramesh@bhaskarsilkmills.in"


@pytest.fixture
def as_user(monkeypatch):
    monkeypatch.setenv("ADMIN_EMAILS", ADMIN)
    tokens = []

    def set_user(email):
        tokens.append(google_login.CURRENT_USER.set(email))

    yield set_user
    for t in reversed(tokens):
        google_login.CURRENT_USER.reset(t)


@pytest.mark.parametrize("sql", ["SELECT * FROM dept_weekly_scores", "select doer from WAREHOUSE.Dept_Stage_Jobs",
                                 'SELECT * FROM "dept_weekly_scores"', 'SELECT * FROM U&"\\0064ept_stage_jobs"',
                                 "SELECT schema_to_xml('warehouse', true, false, '')",
                                 "SELECT query_to_xml('select * from ' || 'de' || 'pt_weekly_scores', true, false, '')",
                                 "SELECT * FROM ts_stat('select to_tsvector(doer) from de' || 'pt_stage_jobs')",
                                 "SELECT set_config('role', 'none', true)"])
def test_non_admin_sql_on_dept_refused(as_user, sql):
    as_user(USER)
    assert not tools.dept_allowed()
    with pytest.raises(ToolInputError, match="Only admins"):
        tools.sql_query({"sql": sql})


def test_non_admin_describe_refused(as_user):
    as_user(USER)
    with pytest.raises(ToolInputError, match="Only admins"):
        tools.sql_describe({"table": "dept_stage_jobs"})


@pytest.mark.db
def test_admin_sql_on_dept_runs(as_user):
    departments.init()
    as_user(ADMIN)
    assert tools.dept_allowed()
    out = tools.sql_query({"sql": "SELECT COUNT(*) AS n FROM dept_weekly_scores"})
    assert out["columns"] == ["n"]


@pytest.mark.db
def test_list_tables_hides_dept_for_non_admin(as_user):
    departments.init()
    as_user(USER)
    assert not any(t["table"].startswith("dept_") for t in tools.sql_list_tables({})["tables"])
    as_user(ADMIN)
    assert {"dept_stage_jobs", "dept_weekly_scores"} <= {t["table"] for t in tools.sql_list_tables({})["tables"]}


def test_prompt_mentions_dept_tables():
    assert "dept_weekly_scores" in orchestrator.DATA_DICTIONARY and "dept_stage_jobs" in orchestrator.DATA_DICTIONARY
    skill = (Path(__file__).resolve().parent.parent / "skills" / "fms.md").read_text(encoding="utf-8")
    assert "dept_weekly_scores" in skill and "dept_stage_jobs" in skill


def test_sheet_tool_refuses_dept_sql(as_user):
    from app import gsheets
    as_user(USER)
    with pytest.raises(gsheets.SheetError, match="Only admins"):
        gsheets.sql_rows("SELECT * FROM dept_weekly_scores")


@pytest.mark.db
def test_watch_refuses_dept_sql_for_non_admin(client, as_user):
    from app import auth
    body = {"name": "x", "sql": "SELECT COUNT(*) FROM dept_stage_jobs", "op": ">", "threshold": 1, "channel": "x"}
    h = {"authorization": "Bearer " + auth.make_token(USER)[0]}
    r = client.post("/api/watches", json=body, headers=h)
    assert r.status_code == 403 and "Only admins" in r.json()["detail"]


def test_prompt_and_skill_teach_company_formula():
    assert "score_pct" in orchestrator.DATA_DICTIONARY and "not_done_pct" not in orchestrator.DATA_DICTIONARY
    skill = (Path(__file__).resolve().parent.parent / "skills" / "fms.md").read_text(encoding="utf-8")
    assert "-(Pending + Late / 2) / Planned x 100" in skill
    assert "% work not done on time" not in skill  # the old two-KPI table is gone
    assert "daily rows ko kabhi mat jodo" in skill  # summing daily tabs counts a pending job again each day
    assert "140" in skill and "-17.86" in skill  # worked example from the Task Count tab
