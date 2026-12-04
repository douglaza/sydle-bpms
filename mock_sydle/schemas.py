from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

COMPLIANCE_ROLE = "compliance_analyst"


class ProcessStatus(StrEnum):
    IN_REVIEW = "in_review"
    APPROVED = "approved"
    REJECTED = "rejected"


class TaskStatus(StrEnum):
    PENDING = "pending"
    COMPLETED = "completed"


class TokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client_id: str = Field(min_length=1)
    client_secret: str = Field(min_length=1)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["Bearer"] = "Bearer"
    expires_in: int


class FailureModeUpdate(BaseModel):
    failure_mode: Literal["none", "http_500", "http_500_once", "latency", "expired_token"]


class InstanceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    data: dict[str, Any] = Field(default_factory=dict)


class InstanceResponse(BaseModel):
    id: str
    process_key: Literal["account_onboarding"]
    status: ProcessStatus
    data: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class TaskResponse(BaseModel):
    id: str
    instance_id: str
    role: str
    status: TaskStatus
    created_at: datetime
    completed_at: datetime | None = None


class TaskCompletion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: Literal["approved", "rejected"]
    reason: str = Field(min_length=2, max_length=500)
    decided_by: str = Field(min_length=2, max_length=100)


class WebhookDeliveryResponse(BaseModel):
    delivered: bool
    http_status: int | None
    error: str | None
    attempted_at: datetime


class HistoryResponse(BaseModel):
    id: int
    instance_id: str
    from_status: ProcessStatus | None
    to_status: ProcessStatus
    event_type: Literal["status_changed"]
    details: dict[str, Any]
    occurred_at: datetime
    webhook_deliveries: list[WebhookDeliveryResponse] = Field(default_factory=list)
