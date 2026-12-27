import os
import tempfile

os.environ["CP_DATA_DIR"] = tempfile.mkdtemp()
os.environ["CP_ADMIN_PASSWORD"] = "test-password-1"
os.environ["CP_AI_URL"] = "http://127.0.0.1:1"  # nothing listens here
os.environ["CP_SCHEDULER"] = "0"  # tests run the checks themselves
os.environ.pop("CP_DATABASE_URL", None)

import pytest
from fastapi.testclient import TestClient

from app.db import Base, engine
from app.main import app
from app.services import ai_worker


@pytest.fixture
def client():
    ai_worker.wait_idle()
    Base.metadata.drop_all(engine)
    with TestClient(app) as test_client:
        yield test_client
    ai_worker.wait_idle()


@pytest.fixture
def admin(client):
    body = {"username": "admin", "password": "test-password-1"}
    token = client.post("/api/login", json=body).json()["token"]
    return {"Authorization": f"Bearer {token}"}
