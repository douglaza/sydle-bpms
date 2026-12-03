from __future__ import annotations

import json
import random
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request

from mock_services.schemas import FxConvertRequest, FxConvertResponse, FxRatesConfig

router = APIRouter(tags=["Foreign exchange"])
RATES_PATH = Path(__file__).parent / "data" / "fx_rates.json"
with RATES_PATH.open(encoding="utf-8") as rates_file:
    FX_CONFIG = FxRatesConfig.model_validate(json.load(rates_file))
RATES: dict[str, Decimal] = FX_CONFIG.rates
CENT = Decimal("0.01")


@router.post("/fx/convert", response_model=FxConvertResponse)
async def convert_currency(body: FxConvertRequest, request: Request) -> FxConvertResponse:
    if body.from_currency not in RATES:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported source currency: {body.from_currency}",
        )
    if body.to_currency not in RATES:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported target currency: {body.to_currency}",
        )

    base_rate = RATES[body.to_currency] / RATES[body.from_currency]
    variation_percent = Decimal("0")
    max_variation = request.app.state.settings.fx_max_variation_percent
    if body.apply_variation and max_variation > 0 and body.from_currency != body.to_currency:
        variation_percent = Decimal(str(random.uniform(-max_variation, max_variation)))
    effective_rate = base_rate * (Decimal("1") + variation_percent / Decimal("100"))
    converted_amount = (body.amount * effective_rate).quantize(CENT, rounding=ROUND_HALF_UP)

    return FxConvertResponse(
        amount=float(body.amount),
        from_currency=body.from_currency,
        to_currency=body.to_currency,
        converted_amount=float(converted_amount),
        base_exchange_rate=float(base_rate),
        exchange_rate=float(effective_rate),
        variation_percent=float(variation_percent),
    )
