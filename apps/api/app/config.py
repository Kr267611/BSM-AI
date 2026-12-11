"""Settings, read once from the environment (.env in apps/api)."""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# On a server, point DATA_DIR at a persistent disk (e.g. /var/data on Render).
DATA_DIR = Path(os.getenv("DATA_DIR") or BASE_DIR / "data")
DATA_DIR.mkdir(parents=True, exist_ok=True)
DOCS_DIR = BASE_DIR / "sample_docs"
WAREHOUSE_DB = DATA_DIR / "warehouse.sqlite"
APP_DB = DATA_DIR / "app.sqlite"


def _f(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


USD_INR = _f("USD_INR", 88)
TOTAL_BUDGET_INR = _f("TOTAL_BUDGET_INR", 200_000)
MONTHLY_BUDGET_INR = _f("MONTHLY_BUDGET_INR", 16_000)
MAX_STEPS = int(_f("AGENT_MAX_STEPS", 15))
MAX_SECONDS = _f("AGENT_MAX_SECONDS", 120)
MAX_COST_INR_PER_RUN = _f("AGENT_MAX_COST_INR_PER_RUN", 60)
SQL_ROW_LIMIT = 500
ROWS_TO_MODEL = 40  # rows of a result the model sees; the UI gets the full preview

ROUTER_MODE = os.getenv("ROUTER_MODE", "auto").lower()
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
    return provider == "demo"
