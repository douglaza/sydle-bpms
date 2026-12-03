from __future__ import annotations

import asyncio
import time
from typing import Any, Protocol
from urllib.parse import urljoin

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.domain.models import ComplianceDecision
from mock_sydle.schemas import (
    HistoryResponse,
    InstanceResponse,
    TaskCompletion,
    TaskResponse,
    TaskStatus,
    TokenRequest,
    TokenResponse,
)


class SydleClient(Protocol):
    async def create_instance(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str,
    ) -> InstanceResponse: ...

    async def get_instance(self, instance_id: str) -> InstanceResponse: ...

    async def get_history(self, instance_id: str) -> list[HistoryResponse]: ...

    async def get_tasks(
        self,
        *,
        role: str,
        task_status: TaskStatus = TaskStatus.PENDING,
    ) -> list[TaskResponse]: ...

    async def complete_task(
        self,
        task_id: str,
        decision: ComplianceDecision,
    ) -> TaskResponse: ...


class SydleAPIError(RuntimeError):
    def __init__(self, status_code: int, endpoint: str) -> None:
        self.status_code = status_code
        self.endpoint = endpoint
        super().__init__(f"Sydle API request to {endpoint} failed with HTTP {status_code}")


class RetryableSydleError(RuntimeError):
    def __init__(self, status_code: int) -> None:
        self.status_code = status_code
        super().__init__(f"Sydle API returned retryable HTTP {status_code}")


class MockSydleClient:
    def __init__(
        self,
        base_url: str,
        client_id: str,
        client_secret: str,
        *,
        http_client: httpx.AsyncClient | None = None,
        max_attempts: int = 4,
        retry_initial_delay: float = 0.1,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._client_id = client_id
        self._client_secret = client_secret
        self._http = http_client or httpx.AsyncClient(timeout=10)
        self._owns_http_client = http_client is None
        self._max_attempts = max_attempts
        self._retry_initial_delay = retry_initial_delay
        self._access_token: str | None = None
        self._token_deadline = 0.0
        self._token_lock = asyncio.Lock()

    async def __aenter__(self) -> MockSydleClient:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        if self._owns_http_client:
            await self._http.aclose()

    async def create_instance(
        self,
        data: dict[str, Any],
        *,
        idempotency_key: str,
    ) -> InstanceResponse:
        response = await self._authenticated_request(
            "POST",
            "/processes/account_onboarding/instances",
            json={"data": data},
            headers={"Idempotency-Key": idempotency_key},
        )
        return InstanceResponse.model_validate(response.json())

    async def get_instance(self, instance_id: str) -> InstanceResponse:
        response = await self._authenticated_request("GET", f"/instances/{instance_id}")
        return InstanceResponse.model_validate(response.json())

    async def get_history(self, instance_id: str) -> list[HistoryResponse]:
        response = await self._authenticated_request(
            "GET",
            f"/instances/{instance_id}/history",
        )
        return [HistoryResponse.model_validate(item) for item in response.json()]

    async def get_tasks(
        self,
        *,
        role: str,
        task_status: TaskStatus = TaskStatus.PENDING,
    ) -> list[TaskResponse]:
        response = await self._authenticated_request(
            "GET",
            "/tasks",
            params={"role": role, "status": task_status.value},
        )
        return [TaskResponse.model_validate(item) for item in response.json()]

    async def complete_task(
        self,
        task_id: str,
        decision: ComplianceDecision,
    ) -> TaskResponse:
        if decision.status.value not in {"approved", "rejected"}:
            raise ValueError("Only approved or rejected decisions can complete a task")
        body = TaskCompletion(
            outcome=decision.status.value,
            reason=decision.reason,
            decided_by=decision.decided_by,
        )
        response = await self._authenticated_request(
            "POST",
            f"/tasks/{task_id}/complete",
            json=body.model_dump(mode="json"),
        )
        return TaskResponse.model_validate(response.json())

    async def _authenticated_request(
        self,
        method: str,
        endpoint: str,
        *,
        json: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        token = await self._get_access_token()
        response = await self._send_authenticated(
            method,
            endpoint,
            token,
            json=json,
            params=params,
            headers=headers,
        )
        if response.status_code == httpx.codes.UNAUTHORIZED:
            token = await self._get_access_token(rejected_token=token)
            response = await self._send_authenticated(
                method,
                endpoint,
                token,
                json=json,
                params=params,
                headers=headers,
            )
        if response.is_error:
            raise SydleAPIError(response.status_code, endpoint)
        return response

    async def _send_authenticated(
        self,
        method: str,
        endpoint: str,
        token: str,
        *,
        json: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        request_headers = {**(headers or {}), "Authorization": f"Bearer {token}"}
        return await self._send_with_retries(
            method,
            endpoint,
            json=json,
            params=params,
            headers=request_headers,
        )

    async def _get_access_token(self, rejected_token: str | None = None) -> str:
        if self._token_is_valid() and self._access_token != rejected_token:
            return self._access_token
        async with self._token_lock:
            if self._token_is_valid() and self._access_token != rejected_token:
                return self._access_token
            response = await self._send_with_retries(
                "POST",
                "/auth/token",
                json=TokenRequest(
                    client_id=self._client_id,
                    client_secret=self._client_secret,
                ).model_dump(),
            )
            if response.is_error:
                raise SydleAPIError(response.status_code, "/auth/token")
            token_response = TokenResponse.model_validate(response.json())
            refresh_margin = min(30.0, token_response.expires_in * 0.1)
            self._access_token = token_response.access_token
            self._token_deadline = time.monotonic() + token_response.expires_in - refresh_margin
            return self._access_token

    def _token_is_valid(self) -> bool:
        return self._access_token is not None and time.monotonic() < self._token_deadline

    async def _send_with_retries(
        self,
        method: str,
        endpoint: str,
        *,
        json: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        @retry(
            retry=retry_if_exception_type((httpx.TransportError, RetryableSydleError)),
            stop=stop_after_attempt(self._max_attempts),
            wait=wait_exponential(
                multiplier=self._retry_initial_delay,
                min=self._retry_initial_delay,
                max=2.0,
            ),
            reraise=True,
        )
        async def send() -> httpx.Response:
            url = urljoin(f"{self._base_url}/", endpoint.lstrip("/"))
            response = await self._http.request(
                method,
                url,
                json=json,
                params=params,
                headers=headers,
            )
            if response.status_code >= 500:
                raise RetryableSydleError(response.status_code)
            return response

        return await send()
