from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.domain.models import Applicant, ComplianceDecision, Document, RiskAssessment
from mock_services.schemas import FxConvertResponse, ScreeningMatch
from mock_sydle.schemas import HistoryResponse, ProcessStatus, TaskStatus


class ApplicationSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    applicant: Applicant
    documents: list[Document]


class CountryInfo(BaseModel):
    code: str
    name: str
    accepted_documents: list[str]
    country_risk: int
    currency: str
    minimum_age: int


class ApplicantSummary(BaseModel):
    full_name: str
    date_of_birth: str
    nationality: str
    residence_country: str
    tax_id: str
    income: float
    income_currency: str
    occupation: str
    is_pep: bool


class DocumentSummary(BaseModel):
    document_type: str
    document_number: str
    issuing_country: str
    issue_date: str
    expiry_date: str


class TimelineStep(BaseModel):
    key: str
    label: str
    status: Literal["complete", "current", "pending"]
    occurred_at: datetime | None = None


class ApplicationCreated(BaseModel):
    id: str
    status: ProcessStatus
    risk_assessment: RiskAssessment
    decision: ComplianceDecision


class ApplicationDetail(ApplicationCreated):
    created_at: datetime
    updated_at: datetime
    applicant: ApplicantSummary
    documents: list[DocumentSummary]
    screening_matches: list[ScreeningMatch]
    income_conversion: FxConvertResponse
    history: list[HistoryResponse]
    timeline: list[TimelineStep]


class ComplianceTaskSummary(BaseModel):
    id: str
    instance_id: str
    status: TaskStatus
    created_at: datetime
    applicant_name: str
    process_status: ProcessStatus
    risk_score: int
    risk_level: str
    decision: ComplianceDecision
    elapsed_seconds: int
    overdue: bool


class ComplianceDecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approved", "rejected"]
    reason: str = Field(min_length=2, max_length=500)


class FailureModeInput(BaseModel):
    failure_mode: Literal["none", "http_500", "http_500_once", "latency", "expired_token"]


class FailureModeStatus(BaseModel):
    failure_mode: str
    one_time_failures_remaining: int
