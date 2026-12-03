import pytest

from app.domain.models import DecisionStatus, RiskLevel
from app.services.risk import assess_risk, make_decision


def test_low_risk_assessment_is_automatically_approved():
    assessment = assess_risk(
        country_risk=1,
        is_pep=False,
        sanctions_similarity=0,
        converted_income=20_000,
        occupation="Teacher",
    )

    assert assessment.score == 10
    assert assessment.level == RiskLevel.LOW
    assert make_decision(assessment).status == DecisionStatus.APPROVED


def test_pep_and_similar_sanctions_name_require_manual_review():
    assessment = assess_risk(
        country_risk=1,
        is_pep=True,
        sanctions_similarity=90,
        converted_income=20_000,
        occupation="Teacher",
    )

    assert assessment.score == 52
    assert assessment.level == RiskLevel.MEDIUM
    assert assessment.sanctions_match is False
    assert make_decision(assessment).status == DecisionStatus.MANUAL_REVIEW


@pytest.mark.parametrize("similarity", [95, 100])
def test_confirmed_sanctions_similarity_is_rejected(similarity):
    assessment = assess_risk(
        country_risk=1,
        is_pep=False,
        sanctions_similarity=similarity,
        converted_income=20_000,
        occupation="Teacher",
    )

    assert assessment.sanctions_match is True
    assert make_decision(assessment).status == DecisionStatus.REJECTED


def test_high_country_income_and_occupation_risk_requires_manual_review():
    assessment = assess_risk(
        country_risk=5,
        is_pep=False,
        sanctions_similarity=0,
        converted_income=150_000,
        occupation="Cryptocurrency exchange operator",
    )

    assert assessment.score == 85
    assert assessment.level == RiskLevel.HIGH
    assert make_decision(assessment).status == DecisionStatus.MANUAL_REVIEW
