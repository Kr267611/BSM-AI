"""What the AI is told about department scores. Who may read them in chat: test_sql_logins.py, test_access_chat.py."""
from pathlib import Path

from app import orchestrator


def test_prompt_mentions_dept_tables():
    assert "dept_weekly_scores" in orchestrator.DATA_DICTIONARY and "dept_stage_jobs" in orchestrator.DATA_DICTIONARY
    skill = (Path(__file__).resolve().parent.parent / "skills" / "fms.md").read_text(encoding="utf-8")
    assert "dept_weekly_scores" in skill and "dept_stage_jobs" in skill


def test_prompt_and_skill_teach_company_formula():
    assert "score_pct" in orchestrator.DATA_DICTIONARY and "not_done_pct" not in orchestrator.DATA_DICTIONARY
    skill = (Path(__file__).resolve().parent.parent / "skills" / "fms.md").read_text(encoding="utf-8")
    assert "-(Pending + Late / 2) / Planned x 100" in skill
    assert "% work not done on time" not in skill  # the old two-KPI table is gone
    assert "daily rows ko kabhi mat jodo" in skill  # summing daily tabs counts a pending job again each day
    assert "140" in skill and "-17.86" in skill  # worked example from the Task Count tab
