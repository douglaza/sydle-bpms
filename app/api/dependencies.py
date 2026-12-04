from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass

import httpx
from fastapi import Request

from app.clients.mock_services import MockFxClient, MockScreeningClient
from app.clients.sydle import MockSydleClient
from app.services.onboarding import OnboardingService


@dataclass
class ApiClients:
    sydle: MockSydleClient
    screening: MockScreeningClient
    fx: MockFxClient


async def get_clients(request: Request) -> AsyncIterator[ApiClients]:
    settings = request.app.state.settings
    async with httpx.AsyncClient(
        transport=request.app.state.sydle_transport,
        timeout=10,
    ) as sydle_http:
        async with httpx.AsyncClient(
            transport=request.app.state.services_transport,
            timeout=10,
        ) as services_http:
            yield ApiClients(
                sydle=MockSydleClient(
                    settings.sydle_base_url,
                    settings.sydle_client_id,
                    settings.sydle_client_secret,
                    http_client=sydle_http,
                ),
                screening=MockScreeningClient(settings.services_base_url, services_http),
                fx=MockFxClient(settings.services_base_url, services_http),
            )


def create_onboarding_service(clients: ApiClients) -> OnboardingService:
    return OnboardingService(clients.sydle, clients.screening, clients.fx)
