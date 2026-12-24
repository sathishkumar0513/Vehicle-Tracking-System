from fastapi.testclient import TestClient

from app.main import app


def test_health_endpoints() -> None:
    client = TestClient(app)

    root = client.get("/health")
    assert root.status_code == 200
    assert root.json() == {"status": "ok"}

    versioned = client.get("/api/v1/health")
    assert versioned.status_code == 200
    body = versioned.json()
    assert body["status"] == "ok"
    assert body["service"] == "SAJO VTS API"
