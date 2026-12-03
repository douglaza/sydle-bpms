import asyncio

import httpx
import respx

from app.clients.mock_services import MockFxClient, MockScreeningClient
from app.clients.sydle import MockSydleClient


def token_response(token):
    return httpx.Response(
        200,
        json={"access_token": token, "token_type": "Bearer", "expires_in": 3600},
    )


def instance_response(instance_id="instance-001", instance_status="in_review"):
    return {
        "id": instance_id,
        "process_key": "account_onboarding",
        "status": instance_status,
        "data": {"application": {"applicant": {"full_name": "A*** S***"}}},
        "created_at": "2026-12-03T10:00:00+00:00",
        "updated_at": "2026-12-03T10:00:00+00:00",
    }


@respx.mock
def test_mock_sydle_client_authenticates_and_sends_idempotency_key():
    token_route = respx.post("https://sydle.test/auth/token").mock(
        return_value=token_response("access-token")
    )
    create_route = respx.post("https://sydle.test/processes/account_onboarding/instances").mock(
        return_value=httpx.Response(201, json=instance_response())
    )

    async def run_client():
        async with MockSydleClient(
            "https://sydle.test",
            "client-id",
            "client-secret",
        ) as client:
            return await client.create_instance(
                {"application": {"applicant": {"full_name": "Ana Silva"}}},
                idempotency_key="request-001",
            )

    created = asyncio.run(run_client())

    assert created.id == "instance-001"
    assert token_route.call_count == 1
    assert create_route.calls[0].request.headers["Authorization"] == "Bearer access-token"
    assert create_route.calls[0].request.headers["Idempotency-Key"] == "request-001"


@respx.mock
def test_mock_sydle_client_refreshes_token_after_unauthorized_response():
    token_route = respx.post("https://sydle.test/auth/token").mock(
        side_effect=[token_response("expired-token"), token_response("renewed-token")]
    )
    instance_route = respx.get("https://sydle.test/instances/instance-001").mock(
        side_effect=[
            httpx.Response(401, json={"detail": "expired"}),
            httpx.Response(200, json=instance_response()),
        ]
    )

    async def run_client():
        async with MockSydleClient("https://sydle.test", "client-id", "client-secret") as client:
            return await client.get_instance("instance-001")

    instance = asyncio.run(run_client())

    assert instance.id == "instance-001"
    assert token_route.call_count == 2
    assert instance_route.call_count == 2
    assert instance_route.calls[0].request.headers["Authorization"] == "Bearer expired-token"
    assert instance_route.calls[1].request.headers["Authorization"] == "Bearer renewed-token"


@respx.mock
def test_mock_sydle_client_retries_transient_server_errors_with_tenacity():
    respx.post("https://sydle.test/auth/token").mock(return_value=token_response("access-token"))
    instance_route = respx.get("https://sydle.test/instances/instance-001").mock(
        side_effect=[
            httpx.Response(500),
            httpx.Response(503),
            httpx.Response(200, json=instance_response()),
        ]
    )

    async def run_client():
        async with MockSydleClient(
            "https://sydle.test",
            "client-id",
            "client-secret",
            max_attempts=3,
            retry_initial_delay=0,
        ) as client:
            return await client.get_instance("instance-001")

    instance = asyncio.run(run_client())

    assert instance.id == "instance-001"
    assert instance_route.call_count == 3


@respx.mock
def test_mock_auxiliary_clients_call_their_separate_service_base_url():
    screening_route = respx.post("https://services.test/screening").mock(
        return_value=httpx.Response(
            200,
            json={
                "query": "Jordan Sample Person",
                "matched": True,
                "matches": [
                    {
                        "match_id": "MOCK-PEP-001",
                        "full_name": "Jordan Sample Person",
                        "category": "pep",
                        "country": "US",
                        "score": 100,
                    }
                ],
            },
        )
    )
    fx_route = respx.post("https://services.test/fx/convert").mock(
        return_value=httpx.Response(
            200,
            json={
                "amount": 100,
                "from_currency": "USD",
                "to_currency": "BRL",
                "converted_amount": 520,
                "base_exchange_rate": 5.2,
                "exchange_rate": 5.2,
                "variation_percent": 0,
                "rate_source": "mock_fixed",
            },
        )
    )

    async def run_clients():
        async with httpx.AsyncClient() as http_client:
            screening = await MockScreeningClient(
                "https://services.test",
                http_client,
            ).screen("Jordan Sample Person")
            conversion = await MockFxClient(
                "https://services.test",
                http_client,
            ).convert(100, "USD", "BRL")
            return screening, conversion

    screening_result, conversion_result = asyncio.run(run_clients())

    assert screening_result.matched is True
    assert screening_route.calls[0].request.url.host == "services.test"
    assert fx_route.calls[0].request.url.host == "services.test"
    assert conversion_result.converted_amount == 520
