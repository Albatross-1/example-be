import os

from fastapi.testclient import TestClient

from app.main import app

with TestClient(app) as client:
    health = client.get("/api/v1/utils/health-check/")
    assert health.status_code == 200 and health.json() is True
    assert health.headers["X-Albatross-Release"] == os.environ["ALBATROSS_RELEASE"]
    assert "X-Albatross-Node" in health.headers
    readiness = client.get("/api/v1/utils/db-readiness/")
    assert readiness.status_code == 503 and readiness.json() is False
    assert readiness.headers["X-Albatross-Database"] == "unavailable"
