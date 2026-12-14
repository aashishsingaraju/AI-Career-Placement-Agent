import os
import sys
from pathlib import Path

# Run tests offline & deterministic: no Gemini, no network job APIs, in-memory DB.
os.environ["GEMINI_API_KEY"] = ""
os.environ["ENABLE_REMOTIVE"] = "false"
os.environ["ADZUNA_APP_ID"] = ""
os.environ["JSEARCH_API_KEY"] = ""
os.environ["DB_BACKEND"] = "memory"

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import uuid  # noqa: E402

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from backend.main import app

    return TestClient(app)


@pytest.fixture()
def make_user(client):
    """Register a fresh user and return (headers, user)."""
    def _make(name: str = "Test Student"):
        email = f"{uuid.uuid4().hex[:10]}@example.com"
        res = client.post("/auth/register", json={"name": name, "email": email, "password": "s3cure-pass"})
        assert res.status_code == 201, res.text
        body = res.json()
        return {"Authorization": f"Bearer {body['token']}"}, body["user"]
    return _make


@pytest.fixture()
def auth_headers(make_user):
    return make_user()[0]
