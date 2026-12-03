from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter
from rapidfuzz import fuzz, utils

from mock_services.schemas import (
    ScreeningEntity,
    ScreeningMatch,
    ScreeningRequest,
    ScreeningResponse,
)

router = APIRouter(tags=["Screening"])
DATA_PATH = Path(__file__).parent / "data" / "screening_entities.json"

with DATA_PATH.open(encoding="utf-8") as data_file:
    SCREENING_ENTITIES = [ScreeningEntity.model_validate(entity) for entity in json.load(data_file)]


@router.post("/screening", response_model=ScreeningResponse)
async def screen_name(body: ScreeningRequest) -> ScreeningResponse:
    ranked_matches: list[ScreeningMatch] = []
    for entity in SCREENING_ENTITIES:
        score = fuzz.WRatio(
            body.full_name,
            entity.full_name,
            processor=utils.default_process,
        )
        if score >= body.minimum_score:
            ranked_matches.append(
                ScreeningMatch(
                    match_id=entity.match_id,
                    full_name=entity.full_name,
                    category=entity.category,
                    country=entity.country,
                    score=round(score, 2),
                )
            )

    ranked_matches.sort(key=lambda match: (-match.score, match.match_id))
    matches = ranked_matches[: body.max_results]
    return ScreeningResponse(
        query=body.full_name,
        matched=bool(matches),
        matches=matches,
    )
