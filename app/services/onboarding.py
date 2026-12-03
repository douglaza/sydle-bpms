from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import date

from pydantic import BaseModel

from app.clients.mock_services import FxClient, ScreeningClient
from app.clients.sydle import SydleAPIError, SydleClient
from app.domain.countries import CountryConfig, load_countries
from app.domain.models import (
    Applicant,
    ComplianceDecision,
    DecisionStatus,
    Document,
    RiskAssessment,
)
from app.services.risk import assess_risk, make_decision
from mock_services.schemas import ScreeningCategory
from mock_sydle.schemas import COMPLIANCE_ROLE, InstanceResponse, ProcessStatus, TaskStatus

logger = logging.getLogger(__name__)


class OnboardingInputError(ValueError):
    pass


class OnboardingResult(BaseModel):
    instance: InstanceResponse
    risk_assessment: RiskAssessment
    decision: ComplianceDecision


def mask_name(full_name: str) -> str:
    return " ".join(f"{part[0]}***" for part in full_name.split() if part)


class OnboardingService:
    def __init__(
        self,
        sydle_client: SydleClient,
        screening_client: ScreeningClient,
        fx_client: FxClient,
        countries: Mapping[str, CountryConfig] | None = None,
    ) -> None:
        self._sydle = sydle_client
        self._screening = screening_client
        self._fx = fx_client
        self._countries = dict(countries) if countries is not None else load_countries()

    async def submit(
        self,
        applicant: Applicant,
        documents: list[Document],
        *,
        idempotency_key: str,
    ) -> OnboardingResult:
        if not idempotency_key.strip() or len(idempotency_key) > 255:
            raise OnboardingInputError("Idempotency key must contain between 1 and 255 characters")

        country = self._validate_application(applicant, documents)
        screening_result = await self._screening.screen(applicant.full_name)
        sanctions_matches = [
            match.score
            for match in screening_result.matches
            if match.category == ScreeningCategory.SANCTIONS
        ]
        pep_match = any(
            match.category == ScreeningCategory.PEP for match in screening_result.matches
        )
        fx_result = await self._fx.convert(
            applicant.income,
            applicant.income_currency,
            "USD",
        )
        assessment = assess_risk(
            country_risk=country.country_risk,
            is_pep=applicant.is_pep or pep_match,
            sanctions_similarity=max(sanctions_matches, default=0),
            converted_income=fx_result.converted_amount,
            occupation=applicant.occupation,
        )
        decision = make_decision(assessment)
        application_data = {
            "applicant": applicant.model_dump(mode="json"),
            "documents": [document.model_dump(mode="json") for document in documents],
        }
        process_data = {
            "application": application_data,
            "risk_assessment": assessment.model_dump(mode="json"),
            "screening_matches": [
                match.model_dump(mode="json") for match in screening_result.matches
            ],
            "income_conversion": fx_result.model_dump(mode="json"),
            "decision": decision.model_dump(mode="json"),
        }

        logger.info(
            "Starting onboarding applicant=%s country=%s",
            mask_name(applicant.full_name),
            applicant.residence_country,
        )
        instance = await self._sydle.create_instance(
            process_data,
            idempotency_key=idempotency_key,
        )

        assessment = RiskAssessment.model_validate(instance.data["risk_assessment"])
        decision = ComplianceDecision.model_validate(instance.data["decision"])
        instance = await self._apply_automatic_decision(instance, decision)
        logger.info(
            "Onboarding completed instance_id=%s applicant=%s risk_score=%s decision=%s status=%s",
            instance.id,
            mask_name(applicant.full_name),
            assessment.score,
            decision.status.value,
            instance.status.value,
        )
        return OnboardingResult(
            instance=instance,
            risk_assessment=assessment,
            decision=decision,
        )

    def _validate_application(
        self,
        applicant: Applicant,
        documents: list[Document],
    ) -> CountryConfig:
        country = self._countries.get(applicant.residence_country)
        if country is None:
            raise OnboardingInputError(
                f"Unsupported residence country: {applicant.residence_country}"
            )
        if self._age_on(applicant.date_of_birth, date.today()) < country.minimum_age:
            raise OnboardingInputError(
                f"Applicant does not meet the minimum age for {applicant.residence_country}"
            )
        if not documents:
            raise OnboardingInputError("At least one identity document is required")
        accepted_types = {document_type.casefold() for document_type in country.accepted_documents}
        for document in documents:
            if document.document_type.casefold() not in accepted_types:
                raise OnboardingInputError(
                    f"Document type {document.document_type} is not accepted "
                    f"for {applicant.residence_country}"
                )
        return country

    @staticmethod
    def _age_on(birth_date: date, today: date) -> int:
        return (
            today.year
            - birth_date.year
            - ((today.month, today.day) < (birth_date.month, birth_date.day))
        )

    async def _apply_automatic_decision(
        self,
        instance: InstanceResponse,
        decision: ComplianceDecision,
    ) -> InstanceResponse:
        if decision.status == DecisionStatus.MANUAL_REVIEW:
            if instance.status != ProcessStatus.IN_REVIEW:
                raise RuntimeError("Manual review process is not in the expected review state")
            return instance

        target_status = ProcessStatus(decision.status.value)
        if instance.status == ProcessStatus.IN_REVIEW:
            tasks = await self._sydle.get_tasks(
                role=COMPLIANCE_ROLE,
                task_status=TaskStatus.PENDING,
            )
            task = next((item for item in tasks if item.instance_id == instance.id), None)
            if task is None:
                raise RuntimeError("No pending compliance task found for onboarding process")
            try:
                await self._sydle.complete_task(task.id, decision)
            except SydleAPIError as error:
                if error.status_code != 409:
                    raise
                current = await self._sydle.get_instance(instance.id)
                if current.status != target_status:
                    raise
        elif instance.status != target_status:
            raise RuntimeError("Idempotent onboarding result conflicts with stored process status")

        current = await self._sydle.get_instance(instance.id)
        if current.status != target_status:
            raise RuntimeError("Automatic decision was not persisted by the Sydle process")
        return current
