import pytest
from fastapi.testclient import TestClient

from config import Settings, get_settings
from main import app

TOKEN = "test-service-token"


@pytest.fixture
def client():
    app.dependency_overrides[get_settings] = lambda: Settings(ai_service_token=TOKEN, ai_mode="mock")
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_health_needs_no_token(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["mode"] == "mock"


@pytest.mark.parametrize("path", ["/extract", "/assistant/message"])
def test_missing_token_is_rejected(client, path):
    assert client.post(path).status_code == 401


@pytest.mark.parametrize("path", ["/extract", "/assistant/message"])
def test_wrong_token_is_rejected(client, path):
    assert client.post(path, headers={"X-Service-Token": "wrong"}).status_code == 401


def test_right_token_is_let_through(client):
    response = client.post("/extract", headers={"X-Service-Token": TOKEN})
    assert response.status_code == 422  # past the token check, then refused: no file sent


def test_no_token_configured_rejects_everything():
    app.dependency_overrides[get_settings] = lambda: Settings(ai_service_token="")
    try:
        response = TestClient(app).post("/extract", headers={"X-Service-Token": ""})
        assert response.status_code == 401
    finally:
        app.dependency_overrides.clear()
