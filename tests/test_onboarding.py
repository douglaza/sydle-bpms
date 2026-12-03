import asyncio
import logging
from datetime import date, timedelta

import httpx
import pytest

from app.clients.mock_services import MockFxClient, MockScreeningClient
from app.clients.sydle import MockSydleClient
from app.domain.models import Applicant, DecisionStatus, Document, RiskLevel
from app.services.onboarding import OnboardingInputError, OnboardingService
from mock_services.config import MockServicesSettings
from mock_services.main import create_app as create_mock_services_app
from mock_sydle.config import MockSettings
from mock_sydle.database import initialize_database
from mock_sydle.main import create_app


def make_applicant(
    *,
    full_name="Mariana Souza",
    residence_country="BR",
    income=5_000,
    income_currency="BRL",
    occupation="Teacher",
    is_pep=False,
):
    return Applicant(
        full_name=full_name,
        date_of_birth=date(1988, 7, 10),
        nationality=residence_country,
        residence_country=residence_country,
        tax_id="12345678900",
        income=income,
        income_currency=income_currency,
        occupation=occupation,
        is_pep=is_pep,
    )


def make_document(document_type="CPF"):
    return Document(
        document_type=document_type,
        document_number="DOC-12345",
        issuing_country="BR",
        issue_date=date.today() - timedelta(days=365),
        expiry_date=date.today() + timedelta(days=365),
    )


def run_onboarding(tmp_path, applicant, documents, key, *, caplog=None):
    settings = MockSettings(
        database_path=tmp_path / "onboarding.sqlite3",
        client_id="test-client",
        client_secret="test-secret",
        token_ttl_seconds=3600,
        failure_latency_seconds=0,
    )
    api = create_app(settings)
    services_api = create_mock_services_app(MockServicesSettings())
    initialize_database(settings.database_path)

    async def run():
        sydle_transport = httpx.ASGITransport(app=api)
        services_transport = httpx.ASGITransport(app=services_api)
        async with httpx.AsyncClient(
            transport=sydle_transport,
            base_url="http://mock.test",
        ) as http_client:
            async with httpx.AsyncClient(
                transport=services_transport,
                base_url="http://services.test",
            ) as services_http_client:
                sydle_client = MockSydleClient(
                    "",
                    settings.client_id,
                    settings.client_secret,
                    http_client=http_client,
                    retry_initial_delay=0,
                )
                service = OnboardingService(
                    sydle_client,
                    MockScreeningClient("", services_http_client),
                    MockFxClient("", services_http_client),
                )
                first = await service.submit(
                    applicant,
                    documents,
                    idempotency_key=key,
                )
                history = await sydle_client.get_history(first.instance.id)
                pending_tasks = await sydle_client.get_tasks(role="compliance_analyst")
                return service, sydle_client, first, history, pending_tasks

    if caplog is not None:
        with caplog.at_level(logging.INFO, logger="app.services.onboarding"):
            return asyncio.run(run())
    return asyncio.run(run())


def test_low_risk_onboarding_is_approved_and_idempotent_without_logging_pii(
    tmp_path,
    caplog,
):
    applicant = make_applicant()
    _, _, result, history, pending_tasks = run_onboarding(
        tmp_path,
        applicant,
        [make_document()],
        "onboarding-low-risk-001",
        caplog=caplog,
    )
    assert result.decision.status == DecisionStatus.APPROVED
    assert result.risk_assessment.level == RiskLevel.LOW
    assert result.instance.status.value == "approved"
    assert [event.to_status.value for event in history] == ["in_review", "approved"]
    assert pending_tasks == []
    assert applicant.full_name not in caplog.text
    assert applicant.tax_id not in caplog.text
    assert "M*** S***" in caplog.text
    assert result.instance.data["application"]["applicant"]["tax_id"] == applicant.tax_id

    _, _, replay, replay_history, _ = run_onboarding(
        tmp_path,
        applicant,
        [make_document()],
        "onboarding-low-risk-001",
    )
    assert replay.instance.id == result.instance.id
    assert replay.instance.status == result.instance.status
    assert len(replay_history) == len(history)


def test_pep_applicant_stays_in_manual_compliance_review(tmp_path):
    _, _, result, history, pending_tasks = run_onboarding(
        tmp_path,
        make_applicant(full_name="Jordan Sample Person"),
        [make_document()],
        "onboarding-pep-001",
    )

    assert result.decision.status == DecisionStatus.MANUAL_REVIEW
    assert result.risk_assessment.is_pep is True
    assert result.instance.status.value == "in_review"
    assert [event.to_status.value for event in history] == ["in_review"]
    assert len(pending_tasks) == 1


def test_confirmed_sanctions_match_is_rejected_and_audited(tmp_path):
    _, _, result, history, pending_tasks = run_onboarding(
        tmp_path,
        make_applicant(full_name="Alexandra Example Doe"),
        [make_document()],
        "onboarding-sanctions-001",
    )

    assert result.decision.status == DecisionStatus.REJECTED
    assert result.risk_assessment.sanctions_match is True
    assert result.instance.status.value == "rejected"
    assert [event.to_status.value for event in history] == ["in_review", "rejected"]
    assert history[-1].details["decided_by"] == "system"
    assert pending_tasks == []


def test_high_risk_country_and_high_income_are_routed_for_manual_review(tmp_path):
    applicant = make_applicant(
        full_name="Chris Example",
        residence_country="KP",
        income=150_000,
        income_currency="USD",
    )
    document = make_document("passport")
    document.issuing_country = "KP"
    _, _, result, _, pending_tasks = run_onboarding(
        tmp_path,
        applicant,
        [document],
        "onboarding-high-risk-001",
    )

    assert result.risk_assessment.level == RiskLevel.HIGH
    assert result.risk_assessment.converted_income == 150_000
    assert result.decision.status == DecisionStatus.MANUAL_REVIEW
    assert result.instance.status.value == "in_review"
    assert len(pending_tasks) == 1


def test_onboarding_rejects_unaccepted_documents_before_external_calls():
    class UnusedClient:
        async def screen(self, full_name, *, minimum_score=80):
            pytest.fail(
                f"screening must not run for invalid application: {full_name}, {minimum_score}"
            )

        async def convert(self, amount, from_currency, to_currency):
            pytest.fail(
                "FX must not run for invalid application: "
                f"{amount} {from_currency} to {to_currency}"
            )

        async def create_instance(self, data, *, idempotency_key):
            pytest.fail(
                f"Sydle must not be called for invalid application: {idempotency_key}, {data}"
            )

    service = OnboardingService(UnusedClient(), UnusedClient(), UnusedClient())

    async def submit():
        await service.submit(
            make_applicant(),
            [make_document("passport")],
            idempotency_key="invalid-document-001",
        )

    with pytest.raises(OnboardingInputError, match="not accepted"):
        asyncio.run(submit())
