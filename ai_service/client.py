"""The model behind /extract: Groq in live mode, stored answers in mock mode.

Both have the same read() method, so extract.py doesn't know which one it has.
get_model() picks one from AI_MODE and is a FastAPI dependency, so tests can swap it.
"""

import base64
import hashlib
import json
import logging
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import Depends

from config import Settings, get_settings

log = logging.getLogger(__name__)

MOCK_ANSWERS = Path(__file__).resolve().parent / "mock" / "extract_answers.json"


class ModelTimeout(Exception):
    """The model didn't answer within the time budget. /extract returns 504."""


class ModelOutputError(Exception):
    """The model's answer doesn't fit the schema. Retried once, then /extract returns 502."""


class ModelUnavailable(Exception):
    """The model can't be called at all: no API key, Groq refused the request, Groq is down. 502."""


class GroqVisionModel:
    """qwen/qwen3.8-27b (or AI_MODEL) on Groq, through LangChain's ChatGroq."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.name = settings.ai_model

    def read(self, *, prompt, schema, jpeg, timeout, **_):
        # Imported here so mock mode and the tests don't need Groq's packages loaded.
        import groq
        import httpx
        from langchain_core.messages import HumanMessage
        from langchain_groq import ChatGroq

        if not self.settings.groq_api_key:
            raise ModelUnavailable("GROQ_API_KEY is not set")

        llm = ChatGroq(
            model=self.settings.ai_model,
            api_key=self.settings.groq_api_key,
            temperature=0,
            request_timeout=timeout,
            max_retries=0,  # extract.py decides about retries
        )
        method = self.settings.ai_output_method
        options = {"strict": True} if method == "json_schema" else {}
        reader = llm.with_structured_output(schema, method=method, include_raw=True, **options)

        # The instructions go in the user message next to the image: some vision models
        # on Groq don't accept a system message together with an image.
        text = prompt
        if method == "json_mode":
            # JSON mode doesn't send the schema to the model, so the prompt has to.
            text += "\n\nThe JSON must match this schema:\n" + json.dumps(schema.model_json_schema())
        image_url = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
        message = HumanMessage(content=[
            {"type": "text", "text": text},
            {"type": "image_url", "image_url": {"url": image_url}},
        ])

        try:
            out = reader.invoke([message])
        except (groq.APITimeoutError, httpx.TimeoutException) as exc:
            raise ModelTimeout(str(exc)) from exc
        except groq.BadRequestError as exc:
            # Groq checks JSON output itself and answers 400 json_validate_failed when the
            # model's output doesn't fit. That is bad output, so it is worth one retry.
            if "json_validate_failed" in str(exc):
                raise ModelOutputError(str(exc)) from exc
            log.warning("Groq refused the request: %s", exc)
            raise ModelUnavailable(str(exc)) from exc
        except groq.APIError as exc:
            log.warning("Groq call failed: %s", exc)
            raise ModelUnavailable(str(exc)) from exc

        if out.get("parsing_error") is not None or out.get("parsed") is None:
            raise ModelOutputError(str(out.get("parsing_error") or "No parsed output"))

        from extract import reading_to_answer

        return reading_to_answer(out["parsed"])


@lru_cache
def _mock_answers() -> dict:
    with open(MOCK_ANSWERS, encoding="utf-8") as f:
        return json.load(f)["answers"]


class MockModel:
    """Stored answers for the files in samples/, found by the SHA-256 of the uploaded file.

    An answer can also say {"simulate": "timeout"} or {"simulate": "bad_output"}, so the
    504 and 502 paths can be tried with a real upload. A file we have no answer for reads
    as "nothing readable": every field null, so the customer types the details in.
    """

    name = "mock"

    def read(self, *, original, expected_type, **_):
        entry = _mock_answers().get(hashlib.sha256(original).hexdigest())
        if entry is None:
            return {"doc_type": expected_type, "fields": {}, "confidence": {}}
        if entry.get("simulate") == "timeout":
            raise ModelTimeout("Mock timeout")
        if entry.get("simulate") == "bad_output":
            raise ModelOutputError("Mock bad output")
        return entry["answer"]


def get_model(settings: Annotated[Settings, Depends(get_settings)]):
    if settings.ai_mode == "mock":
        return MockModel()
    return GroqVisionModel(settings)
