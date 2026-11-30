"""Settings read from the .env file at the repository root (see .env.example)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    ai_service_token: str = ""
    groq_api_key: str = ""
    ai_mode: Literal["live", "mock"] = "mock"
    # The only production Groq model that reads images. Also does tool use and strict JSON output.
    ai_model: str = "qwen/qwen3.8-27b"
    model_timeout_seconds: int = 15
    # json_schema = Groq strict structured output. If Groq refuses it together with an image,
    # set AI_OUTPUT_METHOD=json_mode: our own Pydantic check and retry still apply (design 8.1).
    ai_output_method: Literal["json_schema", "json_mode"] = "json_schema"
    max_upload_bytes: int = 5 * 1024 * 1024  # Django checks the same limit first


@lru_cache
def get_settings() -> Settings:
    return Settings()
