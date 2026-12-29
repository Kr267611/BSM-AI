"""Settings, read once from the environment (.env in apps/api)."""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DOCS_DIR = BASE_DIR / "sample_docs"
# Postgres (with pgvector). Render fills this from the database; locally see README.
DATABASE_URL = os.getenv("DATABASE_URL", "")
APP_TZ = os.getenv("APP_TZ", "Asia/Kolkata")


def _f(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


USD_INR = _f("USD_INR", 88)
# A plan to compare the spend with on the Usage page. It never stops an answer: money is no reason to refuse or cut short.
TOTAL_BUDGET_INR = _f("TOTAL_BUDGET_INR", 200_000)
MONTHLY_BUDGET_INR = _f("MONTHLY_BUDGET_INR", 16_000)
# These two only stop a question that would go round in circles; "continue" then carries on from there.
MAX_STEPS = int(_f("AGENT_MAX_STEPS", 40))
MAX_SECONDS = _f("AGENT_MAX_SECONDS", 1800)  # one question; time waiting for an approval does not count
# One model call gets this long; then the next model takes over (so a hung model never stalls a question).
MODEL_TIMEOUT = _f("MODEL_TIMEOUT_SECONDS", 45)
# Claude with thinking, code execution or web search can work for minutes inside one call
CLAUDE_TIMEOUT = _f("CLAUDE_TIMEOUT_SECONDS", 300)
# While an office PC screen session runs (every step carries a screenshot, so it needs more room)
SCREEN_MAX_STEPS = int(_f("SCREEN_MAX_STEPS", 100))
SCREEN_MAX_SECONDS = _f("SCREEN_MAX_SECONDS", 1800)
# Once a screen session starts, its steps run on this Claude model (each step carries a screenshot, so a
# cheaper model saves the most there). Empty keeps the question's own model. A model the person picked stays.
SCREEN_MODEL = os.getenv("SCREEN_MODEL", "claude-sonnet-5-5").strip()
# Claude's own server tools (only used when a Claude model answers):
# code execution with the xlsx/docx/pptx/pdf skills, and web search + fetch. "0" turns one off.
CLAUDE_CODE_EXEC = os.getenv("CLAUDE_CODE_EXEC", "1").strip() != "0"
CLAUDE_WEB_SEARCH = os.getenv("CLAUDE_WEB_SEARCH", "1").strip() != "0"
# Rarely used tools (Chrome, phone, PC, Drive changes) are loaded only when Claude searches for them. "0" = send them all.
CLAUDE_TOOL_SEARCH = os.getenv("CLAUDE_TOOL_SEARCH", "1").strip() != "0"
# Claude keeps the instructions, and chats with breaks, for an hour instead of 5 minutes: writing that costs 2x the input
# price instead of 1.25x, reading it 5% either way. "0" = always 5 minutes.
CLAUDE_LONG_CACHE = os.getenv("CLAUDE_LONG_CACHE", "1").strip() != "0"
WEB_SEARCH_USD = _f("WEB_SEARCH_USD", 0.01)  # per search
SQL_ROW_LIMIT = 500
ROWS_TO_MODEL = 40  # rows of a result the model sees; the UI gets the full preview

ROUTER_MODE = os.getenv("ROUTER_MODE", "auto").lower()
# The answer waits for the AI router; past this many seconds it is skipped and simple rules sort the question.
ROUTER_TIMEOUT = _f("ROUTER_TIMEOUT_SECONDS", 4)
COMPANY_NAME = os.getenv("COMPANY_NAME", "BHASKAR SILK MILLS")
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()]


def has_key(provider: str) -> bool:
    if provider == "anthropic":
        return bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN") or os.getenv("ANTHROPIC_PROFILE"))
    if provider == "openai":
        return bool(os.getenv("OPENAI_API_KEY"))
    if provider == "xai":
        return bool(os.getenv("XAI_API_KEY"))
    if provider == "gemini":
        return bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))
    if provider == "groq":
        return bool(os.getenv("GROQ_API_KEY"))
    if provider == "openrouter":
        return bool(os.getenv("OPENROUTER_API_KEY"))
    if provider == "zai":
        return bool(os.getenv("ZAI_API_KEY"))
    return provider == "demo"
