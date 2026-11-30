"""FirstCover AI service: reads documents and runs the assistant.

Called only by the Django API, never by the browser (docs/ai-service.md).
It has no users, no login and no database. Run it on 127.0.0.1 only:

    uvicorn main:app --host 127.0.0.1 --port 8001
"""

import hmac
import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, Form, Header, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from assistant import get_brain, handle_message

from client import ModelOutputError, ModelTimeout, ModelUnavailable, get_model
from config import Settings, get_settings
from extract import read_document
from images import UnsupportedFile

log = logging.getLogger(__name__)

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
def extract(
    file: UploadFile,
    expected_type: Annotated[Literal["invoice", "id_proof"], Form()],
    settings: Annotated[Settings, Depends(get_settings)],
    model: Annotated[object, Depends(get_model)],
) -> dict:
    """Read an invoice or ID. Contract and errors: docs/ai-service.md, "POST /extract"."""
    data = file.file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(status_code=422, detail="File is larger than 5 MB")
    try:
        return read_document(data, expected_type, model, settings.model_timeout_seconds)
    except UnsupportedFile as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ModelTimeout as exc:
        log.warning("extract %s: model timed out", expected_type)
        raise HTTPException(status_code=504, detail="The model took too long") from exc
    except ModelOutputError as exc:
        log.warning("extract %s: unusable model output twice", expected_type)
        raise HTTPException(status_code=502, detail="The model returned unusable output") from exc
    except ModelUnavailable as exc:
        log.warning("extract %s: model unavailable", expected_type)
        raise HTTPException(status_code=502, detail="The model is unavailable") from exc


class Car(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = Field(max_length=200)
    engine_cc: int = Field(gt=0)
    ex_showroom_price: int = Field(gt=0)
    zone: Literal["A", "B"]
    standard_idv: int | None = None


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["customer", "assistant"]
    text: str = Field(max_length=2000)


class AssistantRequest(BaseModel):
    """No name, phone, email, ID details or session ID: extra fields are refused (ai-service.md)."""

    model_config = ConfigDict(extra="forbid")
    application_id: str = Field(max_length=64)  # only for matching log lines
    message: str = Field(min_length=1, max_length=500)
    keys: dict = Field(default_factory=dict)
    car: Car
    history: list[Turn] = Field(default_factory=list, max_length=50)


@protected.post("/assistant/message")
def assistant_message(
    body: AssistantRequest,
    settings: Annotated[Settings, Depends(get_settings)],
    brain: Annotated[object, Depends(get_brain)],
) -> dict:
    """One chat turn. Contract and errors: docs/ai-service.md, "POST /assistant/message"."""
    try:
        return handle_message(body.model_dump(), brain, settings.model_timeout_seconds)
    except ModelTimeout as exc:
        log.warning("assistant %s: model timed out", body.application_id)
        raise HTTPException(status_code=504, detail="The model took too long") from exc
    except ModelOutputError as exc:
        log.warning("assistant %s: unusable model output twice", body.application_id)
        raise HTTPException(status_code=502, detail="The model returned unusable output") from exc
    except ModelUnavailable as exc:
        log.warning("assistant %s: model unavailable", body.application_id)
        raise HTTPException(status_code=502, detail="The model is unavailable") from exc


app.include_router(protected)
