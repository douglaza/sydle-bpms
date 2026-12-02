from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field


class CountryConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    accepted_documents: list[str]
    country_risk: int = Field(ge=1, le=5)
    currency: str = Field(min_length=3, max_length=3)
    minimum_age: int = Field(ge=0)


def load_countries(path: str | Path | None = None) -> dict[str, CountryConfig]:
    resolved = Path(path) if path else Path(__file__).parents[2] / "config" / "countries.yaml"
    with resolved.open("r", encoding="utf-8") as file:
        data: dict[str, Any] = yaml.safe_load(file)

    raw_countries = data["countries"]
    return {
        code.upper(): CountryConfig.model_validate(country)
        for code, country in raw_countries.items()
    }
