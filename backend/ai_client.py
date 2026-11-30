"""The only place Django calls the AI service (docs/ai-service.md).

Every request carries X-Service-Token. Django never sends the customer's name,
phone, email, user ID or session ID.
"""

import httpx
from django.conf import settings

# A little longer than the AI service's own 15-second model timeout,
# so the service can return its 504 cleanly.
TIMEOUT_SECONDS = 20
HEALTH_TIMEOUT_SECONDS = 3


# Tests set this to an httpx.MockTransport so no AI service needs to run.
transport: httpx.BaseTransport | None = None


class AIServiceError(Exception):
    """The AI service couldn't be reached or returned an error."""


def _client(timeout: float) -> httpx.Client:
    return httpx.Client(
        base_url=settings.AI_SERVICE_URL,
        timeout=timeout,
        headers={"X-Service-Token": settings.AI_SERVICE_TOKEN},
        transport=transport,
    )


def health() -> dict:
    """GET /health. Returns {"ok": bool, "mode": "live" | "mock", "model": str}."""
    try:
        with _client(HEALTH_TIMEOUT_SECONDS) as client:
            response = client.get("/health")
            response.raise_for_status()
            return response.json()
    except httpx.HTTPError as exc:
        raise AIServiceError(str(exc)) from exc
