from fastapi.testclient import TestClient

from app import create_app


def test_healthz_is_public():
    client = TestClient(create_app())
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
