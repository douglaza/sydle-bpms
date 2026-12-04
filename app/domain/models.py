from __future__ import annotations

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Applicant(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=2, max_length=200)
    date_of_birth: date
    nationality: str = Field(min_length=2, max_length=2)
    residence_country: str = Field(min_length=2, max_length=2)
    tax_id: str = Field(min_length=4, max_length=50)
    income: float = Field(gt=0)
    income_currency: str = Field(min_length=3, max_length=3)
    occupation: str = Field(min_length=2, max_length=100)
    is_pep: bool = False

    @field_validator("nationality", "residence_country", "income_currency")
    @classmethod
    def normalize_codes(cls, value: str) -> str:
        return value.upper()

    @field_validator("full_name", "tax_id", "occupation")
    @classmethod
    def strip_whitespace(cls, value: str) -> str:
        return value.strip()

    @field_validator("date_of_birth")
    @classmethod
    def reject_future_birth(cls, value: date) -> date:
        if value >= date.today():
            raise ValueError("date_of_birth must be in the past")
        return value


class Document(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_type: str = Field(min_length=2, max_length=50)
    document_number: str = Field(min_length=2, max_length=100)
    issuing_country: str = Field(min_length=2, max_length=2)
    issue_date: date
    expiry_date: date

    @field_validator("document_type", "document_number")
    @classmethod
    def strip_whitespace(cls, value: str) -> str:
        return value.strip()

    @field_validator("issuing_country")
    @classmethod
    def normalize_country(cls, value: str) -> str:
        return value.upper()

    @model_validator(mode="after")
    def validate_dates(self) -> Document:
        if self.issue_date >= self.expiry_date:
            raise ValueError("issue_date must be before expiry_date")
        if self.expiry_date <= date.today():
            raise ValueError("document has expired")
        return self


class RiskLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class RiskFactorKey(StrEnum):
    COUNTRY = "country"
    PEP = "pep"
    SANCTIONS = "sanctions"
    INCOME = "income"
    OCCUPATION = "occupation"


class RiskFactor(BaseModel):
    key: RiskFactorKey
    points: int = Field(ge=0)


class RiskAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score: int = Field(ge=0, le=100)
    level: RiskLevel
    reasons: list[str] = Field(default_factory=list)
    country_risk: int = Field(ge=1, le=5)
    sanctions_match: bool = False
    sanctions_similarity: float = Field(default=0, ge=0, le=100)
    is_pep: bool = False
    converted_income: float = Field(gt=0)
    factors: list[RiskFactor] = Field(default_factory=list)


class DecisionStatus(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"
    MANUAL_REVIEW = "manual_review"


class ComplianceDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: DecisionStatus
    reason: str = Field(min_length=2, max_length=500)
    decided_by: str
