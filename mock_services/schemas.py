from __future__ import annotations

from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ScreeningCategory(StrEnum):
    SANCTIONS = "sanctions"
    PEP = "pep"


class ScreeningEntity(BaseModel):
    match_id: str = Field(min_length=1)
    full_name: str = Field(min_length=2, max_length=200)
    category: ScreeningCategory
    country: str = Field(min_length=2, max_length=2)


class ScreeningRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=2, max_length=200)
    minimum_score: float = Field(default=80, ge=0, le=100)
    max_results: int = Field(default=10, ge=1, le=50)

    @field_validator("full_name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        normalized = " ".join(value.split())
        if len(normalized) < 2:
            raise ValueError("full_name must contain at least two non-whitespace characters")
        return normalized


class ScreeningMatch(BaseModel):
    match_id: str
    full_name: str
    category: ScreeningCategory
    country: str
    score: float = Field(ge=0, le=100)


class ScreeningResponse(BaseModel):
    query: str
    matched: bool
    matches: list[ScreeningMatch]


class FxConvertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: Decimal = Field(gt=0, max_digits=18, decimal_places=4)
    from_currency: str = Field(min_length=3, max_length=3)
    to_currency: str = Field(min_length=3, max_length=3)
    apply_variation: bool = True

    @field_validator("from_currency", "to_currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        return value.upper()


class FxConvertResponse(BaseModel):
    amount: float
    from_currency: str
    to_currency: str
    converted_amount: float
    base_exchange_rate: float
    exchange_rate: float
    variation_percent: float
    rate_source: str = "mock_fixed"


class FxRatesConfig(BaseModel):
    base_currency: str = Field(min_length=3, max_length=3)
    rates: dict[str, Decimal]

    @model_validator(mode="after")
    def validate_rates(self) -> FxRatesConfig:
        if self.base_currency not in self.rates:
            raise ValueError("base_currency must have a configured rate")
        if self.rates[self.base_currency] != Decimal("1"):
            raise ValueError("base_currency rate must be 1")
        if any(rate <= 0 for rate in self.rates.values()):
            raise ValueError("currency rates must be greater than zero")
        if any(len(currency) != 3 or currency != currency.upper() for currency in self.rates):
            raise ValueError("currency codes must be uppercase three-letter codes")
        return self
