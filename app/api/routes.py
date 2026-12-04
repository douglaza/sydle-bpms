from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Annotated
from urllib.parse import urljoin

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status

from app.api.auth import DemoUser, require_roles
from app.api.dependencies import ApiClients, create_onboarding_service, get_clients
from app.api.scenarios import get_demo_scenarios
from app.api.schemas import (
    ApplicantSummary,
    ApplicationCreated,
    ApplicationDetail,
    ApplicationSubmission,
    ComplianceDecisionInput,
    ComplianceTaskSummary,
    CountryInfo,
    DocumentSummary,
    FailureModeInput,
    FailureModeStatus,
    TimelineStep,
)
from app.domain.countries import load_countries
from app.domain.models import ComplianceDecision, DecisionStatus, RiskAssessment
from mock_services.fx import RATES
from mock_sydle.schemas import COMPLIANCE_ROLE, InstanceResponse, ProcessStatus, TaskStatus

router = APIRouter()
DEMO_APPLICANT = require_roles("applicant")
DEMO_ANALYST = require_roles("analyst")
ANY_DEMO_USER = require_roles("applicant", "analyst")
COMPLIANCE_DEADLINE = timedelta(hours=24)


def mask_identifier(value: str) -> str:
    if not value:
        return ""
    visible = min(4, len(value))
    return f"{'*' * (len(value) - visible)}{value[-visible:]}"


def _decision_for_instance(instance: InstanceResponse, stored: ComplianceDecision, history):
    if instance.status in {ProcessStatus.APPROVED, ProcessStatus.REJECTED} and history:
        latest = history[-1]
        return ComplianceDecision(
            status=DecisionStatus(instance.status.value),
            reason=str(latest.details.get("reason", stored.reason)),
            decided_by=str(latest.details.get("decided_by", stored.decided_by)),
        )
    return stored


async def _application_detail(
    instance_id: str,
    clients: ApiClients,
) -> ApplicationDetail:
    instance, history = await asyncio.gather(
        clients.sydle.get_instance(instance_id),
        clients.sydle.get_history(instance_id),
    )
    data = instance.data
    application = data["application"]
    applicant_data = application["applicant"]
    risk_assessment = RiskAssessment.model_validate(data["risk_assessment"])
    decision = _decision_for_instance(
        instance,
        ComplianceDecision.model_validate(data["decision"]),
        history,
    )
    received_at = history[0].occurred_at if history else instance.created_at
    aml_complete = "screening_matches" in data
    risk_complete = "risk_assessment" in data
    if instance.status == ProcessStatus.IN_REVIEW:
        decision_step_status = "current"
    else:
        decision_step_status = "complete"
    return ApplicationDetail(
        id=instance.id,
        status=instance.status,
        risk_assessment=risk_assessment,
        decision=decision,
        created_at=instance.created_at,
        updated_at=instance.updated_at,
        applicant=ApplicantSummary(
            **{
                **applicant_data,
                "tax_id": mask_identifier(applicant_data["tax_id"]),
            }
        ),
        documents=[
            DocumentSummary(
                **{
                    **document,
                    "document_number": mask_identifier(document["document_number"]),
                }
            )
            for document in application["documents"]
        ],
        screening_matches=data.get("screening_matches", []),
        income_conversion=data["income_conversion"],
        history=history,
        timeline=[
            TimelineStep(
                key="application",
                label="Application received",
                status="complete",
                occurred_at=received_at,
            ),
            TimelineStep(key="documents", label="Documents validated", status="complete"),
            TimelineStep(
                key="aml",
                label="AML screening",
                status="complete" if aml_complete else "pending",
            ),
            TimelineStep(
                key="risk",
                label="Risk assessment",
                status="complete" if risk_complete else "pending",
            ),
            TimelineStep(
                key="decision",
                label="Compliance decision",
                status=decision_step_status,
                occurred_at=history[-1].occurred_at if len(history) > 1 else None,
            ),
        ],
    )


@router.get("/countries", response_model=list[CountryInfo])
async def countries(
    _: Annotated[DemoUser, Depends(ANY_DEMO_USER)],
) -> list[CountryInfo]:
    return [
        CountryInfo(
            code=code,
            name=country.name,
            accepted_documents=country.accepted_documents,
            country_risk=country.country_risk,
            currency=country.currency,
            minimum_age=country.minimum_age,
        )
        for code, country in load_countries().items()
    ]


@router.get("/currencies", response_model=list[str])
async def currencies(
    _: Annotated[DemoUser, Depends(ANY_DEMO_USER)],
) -> list[str]:
    return sorted(RATES)


@router.get("/demo/scenarios")
async def demo_scenarios(
    _: Annotated[DemoUser, Depends(ANY_DEMO_USER)],
) -> dict:
    return get_demo_scenarios()


@router.post(
    "/applications",
    response_model=ApplicationCreated,
    status_code=status.HTTP_201_CREATED,
)
async def submit_application(
    payload: ApplicationSubmission,
    clients: Annotated[ApiClients, Depends(get_clients)],
    _: Annotated[DemoUser, Depends(DEMO_APPLICANT)],
    idempotency_key: Annotated[
        str,
        Header(alias="Idempotency-Key", min_length=1, max_length=255),
    ],
) -> ApplicationCreated:
    result = await create_onboarding_service(clients).submit(
        payload.applicant,
        payload.documents,
        idempotency_key=idempotency_key,
    )
    return ApplicationCreated(
        id=result.instance.id,
        status=result.instance.status,
        risk_assessment=result.risk_assessment,
        decision=result.decision,
    )


@router.get("/applications/{instance_id}", response_model=ApplicationDetail)
async def get_application(
    instance_id: str,
    clients: Annotated[ApiClients, Depends(get_clients)],
    _: Annotated[DemoUser, Depends(ANY_DEMO_USER)],
) -> ApplicationDetail:
    return await _application_detail(instance_id, clients)


@router.get("/compliance/tasks", response_model=list[ComplianceTaskSummary])
async def compliance_tasks(
    clients: Annotated[ApiClients, Depends(get_clients)],
    _user: Annotated[DemoUser, Depends(DEMO_ANALYST)],
) -> list[ComplianceTaskSummary]:
    tasks = await clients.sydle.get_tasks(role=COMPLIANCE_ROLE, task_status=TaskStatus.PENDING)
    now = datetime.now(UTC)

    async def summarize(task):
        instance = await clients.sydle.get_instance(task.instance_id)
        data = instance.data
        risk = RiskAssessment.model_validate(data["risk_assessment"])
        applicant = data["application"]["applicant"]
        elapsed = max(timedelta(), now - task.created_at)
        return ComplianceTaskSummary(
            id=task.id,
            instance_id=task.instance_id,
            status=task.status,
            created_at=task.created_at,
            applicant_name=applicant["full_name"],
            process_status=instance.status,
            risk_score=risk.score,
            risk_level=risk.level.value,
            decision=ComplianceDecision.model_validate(data["decision"]),
            elapsed_seconds=int(elapsed.total_seconds()),
            overdue=elapsed > COMPLIANCE_DEADLINE,
        )

    return await asyncio.gather(*(summarize(task) for task in tasks))


@router.post("/compliance/tasks/{task_id}/decision", response_model=ApplicationDetail)
async def decide_compliance_task(
    task_id: str,
    payload: ComplianceDecisionInput,
    clients: Annotated[ApiClients, Depends(get_clients)],
    user: Annotated[DemoUser, Depends(DEMO_ANALYST)],
) -> ApplicationDetail:
    tasks = await clients.sydle.get_tasks(role=COMPLIANCE_ROLE, task_status=TaskStatus.PENDING)
    task = next((item for item in tasks if item.id == task_id), None)
    if task is None:
        raise HTTPException(status_code=404, detail="Pending compliance task not found")
    decision = ComplianceDecision(
        status=DecisionStatus(payload.decision),
        reason=payload.reason,
        decided_by=user.username,
    )
    await clients.sydle.complete_task(task.id, decision)
    return await _application_detail(task.instance_id, clients)


@router.get("/demo/mock/failure-mode", response_model=FailureModeStatus)
async def get_failure_mode(
    request: Request,
    _: Annotated[DemoUser, Depends(DEMO_ANALYST)],
) -> FailureModeStatus:
    settings = request.app.state.settings
    async with httpx.AsyncClient(
        transport=request.app.state.sydle_transport,
        timeout=10,
    ) as client:
        response = await client.get(
            urljoin(f"{settings.sydle_base_url.rstrip('/')}/", "__demo/failure-mode"),
            headers={"X-Mock-Admin-Secret": settings.mock_admin_secret},
        )
    if response.is_error:
        raise HTTPException(status_code=502, detail="Could not read mock failure settings")
    return FailureModeStatus.model_validate(response.json())


@router.put("/demo/mock/failure-mode", response_model=FailureModeStatus)
async def set_failure_mode(
    payload: FailureModeInput,
    request: Request,
    _: Annotated[DemoUser, Depends(DEMO_ANALYST)],
) -> FailureModeStatus:
    settings = request.app.state.settings
    async with httpx.AsyncClient(
        transport=request.app.state.sydle_transport,
        timeout=10,
    ) as client:
        response = await client.put(
            urljoin(f"{settings.sydle_base_url.rstrip('/')}/", "__demo/failure-mode"),
            json=payload.model_dump(),
            headers={"X-Mock-Admin-Secret": settings.mock_admin_secret},
        )
    if response.is_error:
        raise HTTPException(status_code=502, detail="Could not update mock failure settings")
    return FailureModeStatus.model_validate(response.json())


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
