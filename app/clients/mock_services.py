from __future__ import annotations

from typing import Protocol
from urllib.parse import urljoin

import httpx

from mock_services.schemas import (
    FxConvertRequest,
    FxConvertResponse,
    ScreeningRequest,
    ScreeningResponse,
)


class ScreeningClient(Protocol):
    async def screen(
        self,
        full_name: str,
        *,
        minimum_score: float = 80,
    ) -> ScreeningResponse: ...


class FxClient(Protocol):
    async def convert(
        self,
        amount: float,
        from_currency: str,
        to_currency: str,
    ) -> FxConvertResponse: ...


class MockServicesAPIError(RuntimeError):
    def __init__(self, endpoint: str, status_code: int) -> None:
        self.endpoint = endpoint
        self.status_code = status_code
        super().__init__(f"Mock services request to {endpoint} failed with HTTP {status_code}")


class MockScreeningClient:
    def __init__(self, base_url: str, http_client: httpx.AsyncClient) -> None:
        self._url = urljoin(f"{base_url.rstrip('/')}/", "screening")
        self._http = http_client

    async def screen(
        self,
        full_name: str,
        *,
        minimum_score: float = 80,
    ) -> ScreeningResponse:
        body = ScreeningRequest(full_name=full_name, minimum_score=minimum_score)
        response = await self._http.post(self._url, json=body.model_dump(mode="json"))
        if response.is_error:
            raise MockServicesAPIError("/screening", response.status_code)
        return ScreeningResponse.model_validate(response.json())


class MockFxClient:
    def __init__(self, base_url: str, http_client: httpx.AsyncClient) -> None:
        self._url = urljoin(f"{base_url.rstrip('/')}/", "fx/convert")
        self._http = http_client

    async def convert(
        self,
        amount: float,
        from_currency: str,
        to_currency: str,
    ) -> FxConvertResponse:
        body = FxConvertRequest(
            amount=amount,
            from_currency=from_currency,
            to_currency=to_currency,
            apply_variation=False,
        )
        response = await self._http.post(self._url, json=body.model_dump(mode="json"))
        if response.is_error:
            raise MockServicesAPIError("/fx/convert", response.status_code)
        return FxConvertResponse.model_validate(response.json())
