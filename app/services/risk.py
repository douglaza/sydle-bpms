from __future__ import annotations

from app.domain.models import (
    ComplianceDecision,
    DecisionStatus,
    RiskAssessment,
    RiskFactor,
    RiskFactorKey,
    RiskLevel,
)

SANCTIONS_REVIEW_THRESHOLD = 80
SANCTIONS_CONFIRMED_THRESHOLD = 95
HIGH_INCOME_THRESHOLD = 100_000
MEDIUM_INCOME_THRESHOLD = 50_000
HIGH_RISK_SCORE_THRESHOLD = 60
MEDIUM_RISK_SCORE_THRESHOLD = 30
RISKY_OCCUPATION_KEYWORDS = (
    "crypto",
    "cripto",
    "gambling",
    "jogos de azar",
    "betting",
    "apostas",
    "casino",
    "cassino",
    "money service",
    "currency exchange",
    "câmbio",
    "armas",
    "arms dealer",
)


def assess_risk(
    *,
    country_risk: int,
    is_pep: bool,
    sanctions_similarity: float,
    converted_income: float,
    occupation: str,
) -> RiskAssessment:
    score = country_risk * 10
    factors = [RiskFactor(key=RiskFactorKey.COUNTRY, points=country_risk * 10)]
    reasons = [f"Country risk level contributes {country_risk * 10} points"]

    if is_pep:
        score += 20
        pep_points = 20
        reasons.append("Applicant is classified as a politically exposed person")
    else:
        pep_points = 0
    factors.append(RiskFactor(key=RiskFactorKey.PEP, points=pep_points))

    if sanctions_similarity >= SANCTIONS_REVIEW_THRESHOLD:
        similarity_points = round(sanctions_similarity * 0.25)
        score += similarity_points
        reasons.append(f"Sanctions name similarity contributes {similarity_points} points")
    else:
        similarity_points = 0
    factors.append(RiskFactor(key=RiskFactorKey.SANCTIONS, points=similarity_points))

    if converted_income >= HIGH_INCOME_THRESHOLD:
        score += 20
        income_points = 20
        reasons.append("High converted income contributes 20 points")
    elif converted_income >= MEDIUM_INCOME_THRESHOLD:
        score += 10
        income_points = 10
        reasons.append("Elevated converted income contributes 10 points")
    else:
        income_points = 0
    factors.append(RiskFactor(key=RiskFactorKey.INCOME, points=income_points))

    normalized_occupation = occupation.casefold()
    if any(keyword in normalized_occupation for keyword in RISKY_OCCUPATION_KEYWORDS):
        score += 15
        occupation_points = 15
        reasons.append("Occupation belongs to a configured higher-risk category")
    else:
        occupation_points = 0
    factors.append(RiskFactor(key=RiskFactorKey.OCCUPATION, points=occupation_points))

    score = min(score, 100)
    if score >= HIGH_RISK_SCORE_THRESHOLD:
        level = RiskLevel.HIGH
    elif score >= MEDIUM_RISK_SCORE_THRESHOLD:
        level = RiskLevel.MEDIUM
    else:
        level = RiskLevel.LOW

    return RiskAssessment(
        score=score,
        level=level,
        reasons=reasons,
        country_risk=country_risk,
        sanctions_match=sanctions_similarity >= SANCTIONS_CONFIRMED_THRESHOLD,
        sanctions_similarity=sanctions_similarity,
        is_pep=is_pep,
        converted_income=converted_income,
        factors=factors,
    )


def make_decision(assessment: RiskAssessment) -> ComplianceDecision:
    if assessment.sanctions_match:
        return ComplianceDecision(
            status=DecisionStatus.REJECTED,
            reason="Confirmed sanctions-list match",
            decided_by="system",
        )
    if assessment.level == RiskLevel.LOW:
        return ComplianceDecision(
            status=DecisionStatus.APPROVED,
            reason="Low risk; automatically approved",
            decided_by="system",
        )
    return ComplianceDecision(
        status=DecisionStatus.MANUAL_REVIEW,
        reason="Risk score requires manual compliance review",
        decided_by="system",
    )
