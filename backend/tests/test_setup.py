import httpx
import pytest
from django.test import Client

import ai_client


@pytest.fixture
def client():
    # Enforce CSRF like a real browser (Django's test client skips it by default).
    return Client(enforce_csrf_checks=True)


def test_health_reports_ai_service_up(client, monkeypatch):
    monkeypatch.setattr(ai_client, "health", lambda: {"ok": True, "mode": "mock", "model": "x"})
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "ai_service": {"ok": True, "mode": "mock"}}


def test_health_still_ok_when_ai_service_is_down(client, monkeypatch):
    def down():
        raise ai_client.AIServiceError("connection refused")

    monkeypatch.setattr(ai_client, "health", down)
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "ai_service": {"ok": False, "mode": None}}


def test_csrf_endpoint_sets_readable_cookie(client):
    response = client.get("/api/auth/csrf")
    assert response.status_code == 200
    cookie = response.cookies["csrftoken"]
    assert cookie.value
    assert not cookie["httponly"]


def test_ai_client_sends_service_token(monkeypatch, settings):
    settings.AI_SERVICE_TOKEN = "test-token"
    seen = {}

    def handler(request):
        seen["token"] = request.headers.get("X-Service-Token")
        return httpx.Response(200, json={"ok": True, "mode": "mock", "model": "x"})

    monkeypatch.setattr(ai_client, "transport", httpx.MockTransport(handler))
    assert ai_client.health()["ok"] is True
    assert seen["token"] == "test-token"
