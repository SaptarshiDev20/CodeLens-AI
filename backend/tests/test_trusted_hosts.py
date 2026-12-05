from app.main import app
from fastapi.testclient import TestClient


def test_configured_host_is_accepted():
    with TestClient(
        app,
        base_url="http://localhost",
    ) as client:
        response = client.get("/")

    assert response.status_code == 200


def test_untrusted_host_is_rejected():
    with TestClient(
        app,
        base_url="http://untrusted.example",
    ) as client:
        response = client.get("/")

    assert response.status_code == 400
    assert response.headers["x-frame-options"] == "DENY"


def test_testclient_host_is_accepted():
    with TestClient(app) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"
