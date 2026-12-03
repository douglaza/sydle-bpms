import pytest

from app.domain.models import DecisionStatus, RiskLevel
from app.services.risk import assess_risk, make_decision


def assessment(**overrides):
    values = {
        "country_risk": 1,
        "is_pep": False,
        "sanctions_similarity": 0,
        "converted_income": 20_000,
        "occupation": "Teacher",
    }
    values.update(overrides)
    return assess_risk(**values)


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


@pytest.mark.parametrize(("country_risk", "expected_score"), [(1, 10), (3, 30), (5, 50)])
def test_country_risk_contributes_ten_points_per_level(country_risk, expected_score):
    result = assessment(country_risk=country_risk)

    assert result.score == expected_score
    assert result.country_risk == country_risk


def test_pep_adds_twenty_points_and_a_reason():
    result = assessment(is_pep=True)

    assert result.score == 30
    assert result.is_pep is True
    assert "Applicant is classified as a politically exposed person" in result.reasons


@pytest.mark.parametrize(
    ("similarity", "expected_points", "sanctions_match"),
    [(79, 0, False), (80, 20, False), (94, 24, False), (95, 24, True)],
)
def test_sanctions_similarity_thresholds(similarity, expected_points, sanctions_match):
    result = assessment(sanctions_similarity=similarity)

    assert result.score == 10 + expected_points
    assert result.sanctions_similarity == similarity
    assert result.sanctions_match is sanctions_match


@pytest.mark.parametrize(
    ("converted_income", "expected_score"),
    [(49_999, 10), (50_000, 20), (99_999, 20), (100_000, 30)],
)
def test_income_thresholds_add_risk_points(converted_income, expected_score):
    assert assessment(converted_income=converted_income).score == expected_score


@pytest.mark.parametrize(
    ("occupation", "expected_score"),
    [
        ("Teacher", 10),
        ("Cryptocurrency exchange operator", 25),
        ("BETTING platform manager", 25),
    ],
)
def test_risky_occupation_keywords_are_case_insensitive(occupation, expected_score):
    assert assessment(occupation=occupation).score == expected_score


def test_risk_score_is_capped_at_one_hundred():
    result = assessment(
        country_risk=5,
        is_pep=True,
        sanctions_similarity=100,
        converted_income=100_000,
        occupation="Crypto betting",
    )

    assert result.score == 100
    assert result.level == RiskLevel.HIGH
