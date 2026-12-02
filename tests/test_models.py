from datetime import date, timedelta

import pytest
from pydantic import ValidationError

from app.domain.models import Applicant, ComplianceDecision, Document, RiskAssessment


def test_valid_applicant_is_normalized():
    applicant = Applicant(
        full_name="  Ana Silva  ",
        date_of_birth=date(1990, 5, 10),
        nationality="br",
        residence_country="br",
        tax_id="12345678900",
        income=12_000,
        income_currency="brl",
        occupation="Engineer",
    )

    assert applicant.full_name == "Ana Silva"
    assert applicant.nationality == "BR"
    assert applicant.residence_country == "BR"
    assert applicant.income_currency == "BRL"


def test_applicant_rejects_future_birth_date():
    with pytest.raises(ValidationError):
        Applicant(
            full_name="Ana Silva",
            date_of_birth=date.today() + timedelta(days=1),
            nationality="BR",
            residence_country="BR",
            tax_id="12345678900",
            income=12_000,
            income_currency="BRL",
            occupation="Engineer",
        )


def test_valid_document():
    document = Document(
        document_type="CPF",
        document_number="12345678900",
        issuing_country="br",
        issue_date=date.today() - timedelta(days=365),
        expiry_date=date.today() + timedelta(days=365),
    )

    assert document.issuing_country == "BR"


def test_expired_document_is_rejected():
    with pytest.raises(ValidationError):
        Document(
            document_type="CPF",
            document_number="12345678900",
            issuing_country="BR",
            issue_date=date.today() - timedelta(days=730),
            expiry_date=date.today() - timedelta(days=1),
        )


def test_risk_assessment_and_compliance_decision():
    assessment = RiskAssessment(
        score=25,
        level="low",
        reasons=["Country and income within baseline"],
        country_risk=1,
        converted_income=12_000,
    )
    decision = ComplianceDecision(
        status="approved",
        reason="Automatic approval",
        decided_by="system",
    )

    assert assessment.level.value == "low"
    assert decision.status.value == "approved"
