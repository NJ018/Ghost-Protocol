"""FirstCover AI service: reads documents and runs the assistant.

Called only by the Django API, never by the browser (docs/ai-service.md).
It has no users, no login and no database. Run it on 127.0.0.1 only:

    uvicorn main:app --host 127.0.0.1 --port 8001
"""

import hmac
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException

from config import Settings, get_settings

app = FastAPI(title="FirstCover AI service", version="0.1.0")


def require_service_token(
    settings: Annotated[Settings, Depends(get_settings)],
    x_service_token: Annotated[str | None, Header()] = None,
) -> None:
    """Reject any call without the shared secret. Fails closed if none is configured."""
    expected = settings.ai_service_token
    if not expected or not x_service_token or not hmac.compare_digest(
        x_service_token.encode(), expected.encode()
    ):
        raise HTTPException(status_code=401, detail="Missing or wrong service token")


@app.get("/health")
def health(settings: Annotated[Settings, Depends(get_settings)]) -> dict:
    """No token needed, so Docker and the README can check it."""
    return {"ok": True, "mode": settings.ai_mode, "model": settings.ai_model}


# Every route on this router needs X-Service-Token.
protected = APIRouter(dependencies=[Depends(require_service_token)])


@protected.post("/extract")
def extract() -> dict:
    raise HTTPException(status_code=501, detail="Document extraction is built in step 6")


@protected.post("/assistant/message")
def assistant_message() -> dict:
    raise HTTPException(status_code=501, detail="The assistant is built in step 9")


app.include_router(protected)
