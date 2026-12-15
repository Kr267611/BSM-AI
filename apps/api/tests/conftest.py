"""Test settings. Tests marked `db` need Postgres (DATABASE_URL); without it they are skipped.
Nothing here talks to Google or to a paid model."""

import os
import sys
from pathlib import Path

import pytest

# Must be set before any app module is imported (auth reads them at import time).
os.environ.update({
    "APP_PASSWORD": "test-password", "APP_SECRET": "test-secret-not-for-production",
    "GOOGLE_CLIENT_ID": "test-client", "GOOGLE_CLIENT_SECRET": "test-secret",
    "ALLOWED_EMAIL_DOMAIN": "bhaskarsilkmills.in", "PUBLIC_WEB_URL": "http://localhost:3000",
    "GDRIVE_SAMPLE": "1", "ADMIN_EMAILS": "",
})
for k in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "XAI_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY",
          "OPENROUTER_API_KEY", "ZAI_API_KEY", "ELEVENLABS_API_KEY", "GOOGLE_SERVICE_ACCOUNT_JSON",
          "LANGFUSE_SECRET_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_PROJECT_ID", "LANGFUSE_SEND_TEXT"):
    os.environ.pop(k, None)  # tests never call a real model, Google or Langfuse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

HAS_DB = bool(os.getenv("DATABASE_URL"))


def pytest_collection_modifyitems(items):
    skip = pytest.mark.skip(reason="needs Postgres: set DATABASE_URL")
    for item in items:
        if "db" in item.keywords and not HAS_DB:
            item.add_marker(skip)


def pytest_configure(config):
    config.addinivalue_line("markers", "db: needs a Postgres database")


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app import main
    with TestClient(main.app) as c:
        yield c


@pytest.fixture
def fake_drive():
    from app import evals, google_login, mydrive
    drive = evals.FakeDrive()
    t1 = mydrive.FAKE.set(drive)
    t2 = google_login.CURRENT_USER.set("tester@bhaskarsilkmills.in")
    yield drive
    mydrive.FAKE.reset(t1)
    google_login.CURRENT_USER.reset(t2)
