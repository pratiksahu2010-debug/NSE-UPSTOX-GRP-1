from fastapi.testclient import TestClient

from app.main import app


def test_ping_get_returns_empty_http_200():
    response = TestClient(app).get("/ping")

    assert response.status_code == 200
    assert response.content == b""


def test_ping_head_returns_empty_http_200():
    response = TestClient(app).head("/ping")

    assert response.status_code == 200
    assert response.content == b""
