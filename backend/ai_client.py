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
    """The AI service couldn't be reached or returned an error.

    status is the HTTP status the AI service returned, or None if it didn't answer.
    Whatever the reason, the customer gets manual entry (extraction) or "assistant offline"
    (chat); kind only changes how loudly we log it (ai-service.md, "Errors").
    """

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status

    @property
    def kind(self):
        if self.status is None:
            return "unreachable"
        if self.status == 401:
            return "config"  # the two services have different AI_SERVICE_TOKEN values
        if self.status == 422:
            return "bad_request"  # a bug on our side
        if self.status == 504:
            return "timeout"
        return "model_failed"  # 502: unusable output twice, or the model is down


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


def extract(data: bytes, expected_type: str) -> dict:
    """POST /extract. Returns {"doc_type", "fields", "confidence", "meta"} (ai-service.md).

    Sends only the file and the expected type: never anything about the customer.
    Raises AIServiceError for any failure, including a timeout of our own.
    """
    try:
        with _client(TIMEOUT_SECONDS) as client:
            response = client.post(
                "/extract",
                files={"file": ("upload", data, "application/octet-stream")},
                data={"expected_type": expected_type},
            )
    except httpx.HTTPError as exc:
        raise AIServiceError(f"AI service unreachable: {exc}") from exc
    if response.status_code != 200:
        raise AIServiceError(f"AI service answered {response.status_code}", status=response.status_code)
    try:
        body = response.json()
    except ValueError as exc:
        raise AIServiceError("AI service answered with something that isn't JSON", status=502) from exc
    if not isinstance(body, dict) or not isinstance(body.get("fields"), dict):
        raise AIServiceError("AI service answer is missing fields", status=502)
    return body


def assistant_message(payload: dict) -> dict:
    """POST /assistant/message. Returns the AI service's reply (ai-service.md).

    payload holds only the message, preference keys, car details, the last turns and the
    application ID (for log lines). Raises AIServiceError for any failure.
    """
    try:
        with _client(TIMEOUT_SECONDS) as client:
            response = client.post("/assistant/message", json=payload)
    except httpx.HTTPError as exc:
        raise AIServiceError(f"AI service unreachable: {exc}") from exc
    if response.status_code != 200:
        raise AIServiceError(f"AI service answered {response.status_code}", status=response.status_code)
    try:
        body = response.json()
    except ValueError as exc:
        raise AIServiceError("AI service answered with something that isn't JSON", status=502) from exc
    if (not isinstance(body, dict) or not isinstance(body.get("reply"), str)
            or not isinstance(body.get("plans"), list) or not isinstance(body.get("keys_update"), dict)):
        raise AIServiceError("AI service answer is missing reply, plans or keys_update", status=502)
    return body
