from __future__ import annotations

import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator

FailureMode = Literal["none", "http_500", "http_500_once", "latency", "expired_token"]


class MockSettings(BaseModel):
    database_path: Path = Path("mock_sydle/data/mock_sydle.sqlite3")
    client_id: str = Field(min_length=1)
    client_secret: str = Field(min_length=1)
    token_ttl_seconds: int = Field(gt=0)
    failure_mode: FailureMode = "none"
    failure_latency_seconds: float = Field(ge=0)
    fx_max_variation_percent: float = Field(default=0, ge=0, le=20)
    webhook_urls: list[str] = Field(default_factory=list)

    @field_validator("webhook_urls")
    @classmethod
    def validate_webhook_urls(cls, urls: list[str]) -> list[str]:
        for url in urls:
            parsed = urlsplit(url)
            try:
                parsed.port
            except ValueError as exc:
                raise ValueError("webhook URLs must contain a valid port") from exc
            if parsed.scheme not in {"http", "https"} or not parsed.hostname:
                raise ValueError("webhook URLs must use http:// or https://")
        return urls

    @classmethod
    def from_env(cls) -> MockSettings:
        raw_urls = os.getenv("MOCK_SYDLE_WEBHOOK_URLS", "")
        return cls(
            database_path=Path(
                os.getenv("MOCK_SYDLE_DATABASE_PATH", "mock_sydle/data/mock_sydle.sqlite3")
            ),
            client_id=os.getenv("MOCK_SYDLE_CLIENT_ID", "demo-client"),
            client_secret=os.getenv("MOCK_SYDLE_CLIENT_SECRET", "demo-secret"),
            token_ttl_seconds=int(os.getenv("MOCK_SYDLE_TOKEN_TTL_SECONDS", "3600")),
            failure_mode=os.getenv("MOCK_SYDLE_FAILURE_MODE", "none"),
            failure_latency_seconds=float(os.getenv("MOCK_SYDLE_FAILURE_LATENCY_SECONDS", "2")),
            fx_max_variation_percent=float(os.getenv("MOCK_FX_MAX_VARIATION_PERCENT", "0")),
            webhook_urls=[url.strip() for url in raw_urls.split(",") if url.strip()],
        )
