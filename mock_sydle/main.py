from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import uuid4

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, status

from mock_services.fx import router as fx_router
from mock_services.screening import router as screening_router
from mock_sydle.config import MockSettings
from mock_sydle.database import connect, initialize_database, transaction
from mock_sydle.schemas import (
    COMPLIANCE_ROLE,
    FailureModeUpdate,
    HistoryResponse,
    InstanceCreate,
    InstanceResponse,
    ProcessStatus,
    TaskCompletion,
    TaskResponse,
    TaskStatus,
    TokenRequest,
    TokenResponse,
    WebhookDeliveryResponse,
)

logger = logging.getLogger(__name__)
ALLOWED_TRANSITIONS = {
    ProcessStatus.IN_REVIEW: {ProcessStatus.APPROVED, ProcessStatus.REJECTED},
}
REQUEST_FAILURES = {"none", "http_500", "http_500_once", "latency", "expired_token"}


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def idempotency_fingerprint(data: dict[str, Any], secret: str) -> str:
    application = data.get("application", data)
    canonical = json.dumps(
        application,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hmac.new(
        secret.encode("utf-8"),
        canonical.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing, invalid, or expired bearer token",
        headers={"WWW-Authenticate": "Bearer"},
    )


def instance_from_row(row: sqlite3.Row) -> InstanceResponse:
    return InstanceResponse(
        id=row["id"],
        process_key=row["process_key"],
        status=row["status"],
        data=json.loads(row["data"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def task_from_row(row: sqlite3.Row) -> TaskResponse:
    return TaskResponse(
        id=row["id"],
        instance_id=row["instance_id"],
        role=row["role"],
        status=row["status"],
        created_at=row["created_at"],
        completed_at=row["completed_at"],
    )


def create_app(settings: MockSettings | None = None) -> FastAPI:
    configured = settings or MockSettings.from_env()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        initialize_database(configured.database_path)
        yield

    app = FastAPI(
        title="Mock Sydle One",
        description=(
            "Mock de onboarding Sydle One para desenvolvimento. "
            "Os contratos desta API são demonstrativos, não oficiais."
        ),
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.settings = configured
    app.state.failure_once_lock = asyncio.Lock()
    app.state.failure_once_remaining = 0
    app.include_router(screening_router)
    app.include_router(fx_router)

    async def authenticate(
        request: Request,
        authorization: Annotated[str | None, Header()] = None,
        x_mock_failure: Annotated[str | None, Header()] = None,
    ) -> str:
        current_settings: MockSettings = request.app.state.settings
        failure: str = x_mock_failure or current_settings.failure_mode
        if failure not in REQUEST_FAILURES:
            raise HTTPException(status_code=400, detail="Unsupported mock failure mode")
        if failure == "http_500_once":
            async with request.app.state.failure_once_lock:
                if request.app.state.failure_once_remaining:
                    request.app.state.failure_once_remaining -= 1
                    raise HTTPException(status_code=500, detail="Simulated one-time Sydle error")
            failure = "none"
        if failure == "http_500":
            raise HTTPException(status_code=500, detail="Simulated Sydle server error")
        if failure == "latency":
            await asyncio.sleep(current_settings.failure_latency_seconds)
        if failure == "expired_token":
            raise unauthorized()

        if authorization is None:
            raise unauthorized()
        parts = authorization.split()
        if len(parts) != 2 or parts[0].lower() != "bearer":
            raise unauthorized()

        digest = token_digest(parts[1])
        with connect(current_settings.database_path) as connection:
            token = connection.execute(
                "SELECT client_id, expires_at FROM tokens WHERE token_hash = ?",
                (digest,),
            ).fetchone()
        if token is None or token["expires_at"] <= time.time():
            raise unauthorized()
        return token["client_id"]

    authenticated = Depends(authenticate)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/__demo/failure-mode")
    async def get_demo_failure_mode(
        request: Request,
        x_mock_admin_secret: Annotated[str | None, Header()] = None,
    ) -> dict[str, str | int]:
        if x_mock_admin_secret is None or not secrets.compare_digest(
            x_mock_admin_secret,
            configured.client_secret,
        ):
            raise unauthorized()
        return {
            "failure_mode": configured.failure_mode,
            "one_time_failures_remaining": request.app.state.failure_once_remaining,
        }

    @app.put("/__demo/failure-mode")
    async def set_demo_failure_mode(
        body: FailureModeUpdate,
        request: Request,
        x_mock_admin_secret: Annotated[str | None, Header()] = None,
    ) -> dict[str, str | int]:
        if x_mock_admin_secret is None or not secrets.compare_digest(
            x_mock_admin_secret,
            configured.client_secret,
        ):
            raise unauthorized()
        configured.failure_mode = body.failure_mode
        request.app.state.failure_once_remaining = int(body.failure_mode == "http_500_once")
        return {
            "failure_mode": configured.failure_mode,
            "one_time_failures_remaining": request.app.state.failure_once_remaining,
        }

    @app.post("/auth/token", response_model=TokenResponse)
    async def issue_token(body: TokenRequest) -> TokenResponse:
        if not (
            secrets.compare_digest(body.client_id, configured.client_id)
            and secrets.compare_digest(body.client_secret, configured.client_secret)
        ):
            raise unauthorized()

        access_token = secrets.token_urlsafe(32)
        expires_in = configured.token_ttl_seconds
        with transaction(configured.database_path) as connection:
            connection.execute(
                "INSERT INTO tokens(token_hash, client_id, expires_at) VALUES (?, ?, ?)",
                (token_digest(access_token), body.client_id, time.time() + expires_in),
            )
        return TokenResponse(access_token=access_token, expires_in=expires_in)

    @app.post(
        "/processes/account_onboarding/instances",
        response_model=InstanceResponse,
        status_code=status.HTTP_201_CREATED,
    )
    async def create_instance(
        body: InstanceCreate,
        request: Request,
        client_id: str = Depends(authenticate),
        idempotency_key: Annotated[
            str | None,
            Header(alias="Idempotency-Key", min_length=1, max_length=255),
        ] = None,
    ) -> InstanceResponse:
        current_settings: MockSettings = request.app.state.settings
        instance_id = str(uuid4())
        task_id = str(uuid4())
        now = utc_now()
        status_value = ProcessStatus.IN_REVIEW
        details = {"reason": "Onboarding instance created"}
        with transaction(current_settings.database_path) as connection:
            if idempotency_key is not None:
                request_hash = idempotency_fingerprint(
                    body.data,
                    current_settings.client_secret,
                )
                existing = connection.execute(
                    """
                    SELECT request_hash, instance_id
                    FROM idempotency_records
                    WHERE client_id = ? AND idempotency_key = ?
                    """,
                    (client_id, idempotency_key),
                ).fetchone()
                if existing is not None:
                    if existing["request_hash"] != request_hash:
                        raise HTTPException(
                            status_code=409,
                            detail=(
                                "Idempotency-Key was already used with different application data"
                            ),
                        )
                    existing_instance = connection.execute(
                        "SELECT * FROM instances WHERE id = ?",
                        (existing["instance_id"],),
                    ).fetchone()
                    if existing_instance is None:
                        raise HTTPException(
                            status_code=500,
                            detail="Idempotency record references a missing instance",
                        )
                    return instance_from_row(existing_instance)

            connection.execute(
                """
                INSERT INTO instances(id, process_key, status, data, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    instance_id,
                    "account_onboarding",
                    status_value.value,
                    json.dumps(body.data),
                    now,
                    now,
                ),
            )
            if idempotency_key is not None:
                connection.execute(
                    """
                    INSERT INTO idempotency_records(
                        client_id, idempotency_key, request_hash, instance_id, created_at
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        client_id,
                        idempotency_key,
                        request_hash,
                        instance_id,
                        now,
                    ),
                )
            connection.execute(
                """
                INSERT INTO tasks(id, instance_id, role, status, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (task_id, instance_id, COMPLIANCE_ROLE, TaskStatus.PENDING.value, now),
            )
            cursor = connection.execute(
                """
                INSERT INTO history(
                    instance_id, from_status, to_status, event_type, details, occurred_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    instance_id,
                    None,
                    status_value.value,
                    "status_changed",
                    json.dumps(details),
                    now,
                ),
            )
            event_id = cursor.lastrowid

        await dispatch_webhooks(
            current_settings,
            event_id,
            instance_id,
            status_value,
            now,
        )
        return InstanceResponse(
            id=instance_id,
            process_key="account_onboarding",
            status=status_value,
            data=body.data,
            created_at=now,
            updated_at=now,
        )

    @app.get(
        "/instances/{instance_id}",
        response_model=InstanceResponse,
        dependencies=[authenticated],
    )
    async def get_instance(instance_id: str, request: Request) -> InstanceResponse:
        current_settings: MockSettings = request.app.state.settings
        with connect(current_settings.database_path) as connection:
            row = connection.execute(
                "SELECT * FROM instances WHERE id = ?",
                (instance_id,),
            ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Instance not found")
        return instance_from_row(row)

    @app.get(
        "/instances/{instance_id}/history",
        response_model=list[HistoryResponse],
        dependencies=[authenticated],
    )
    async def get_instance_history(
        instance_id: str,
        request: Request,
    ) -> list[HistoryResponse]:
        current_settings: MockSettings = request.app.state.settings
        with connect(current_settings.database_path) as connection:
            exists = connection.execute(
                "SELECT 1 FROM instances WHERE id = ?",
                (instance_id,),
            ).fetchone()
            if exists is None:
                raise HTTPException(status_code=404, detail="Instance not found")
            events = connection.execute(
                "SELECT * FROM history WHERE instance_id = ? ORDER BY id",
                (instance_id,),
            ).fetchall()
            history: list[HistoryResponse] = []
            for event in events:
                deliveries = connection.execute(
                    """
                    SELECT delivered, http_status, error, attempted_at
                    FROM webhook_deliveries WHERE event_id = ? ORDER BY id
                    """,
                    (event["id"],),
                ).fetchall()
                history.append(
                    HistoryResponse(
                        id=event["id"],
                        instance_id=event["instance_id"],
                        from_status=event["from_status"],
                        to_status=event["to_status"],
                        event_type=event["event_type"],
                        details=json.loads(event["details"]),
                        occurred_at=event["occurred_at"],
                        webhook_deliveries=[
                            WebhookDeliveryResponse(
                                delivered=bool(delivery["delivered"]),
                                http_status=delivery["http_status"],
                                error=delivery["error"],
                                attempted_at=delivery["attempted_at"],
                            )
                            for delivery in deliveries
                        ],
                    )
                )
        return history

    @app.get(
        "/tasks",
        response_model=list[TaskResponse],
        dependencies=[authenticated],
    )
    async def get_tasks(
        request: Request,
        role: str = Query(default=COMPLIANCE_ROLE, min_length=1, max_length=100),
        task_status: Annotated[
            Literal["pending", "completed"] | None,
            Query(alias="status"),
        ] = TaskStatus.PENDING.value,
    ) -> list[TaskResponse]:
        current_settings: MockSettings = request.app.state.settings
        query = "SELECT * FROM tasks WHERE role = ?"
        params: list[str] = [role]
        if task_status is not None:
            query += " AND status = ?"
            params.append(task_status)
        query += " ORDER BY created_at, id"
        with connect(current_settings.database_path) as connection:
            rows = connection.execute(query, params).fetchall()
        return [task_from_row(row) for row in rows]

    @app.post(
        "/tasks/{task_id}/complete",
        response_model=TaskResponse,
        dependencies=[authenticated],
    )
    async def complete_task(
        task_id: str,
        body: TaskCompletion,
        request: Request,
    ) -> TaskResponse:
        current_settings: MockSettings = request.app.state.settings
        new_status = ProcessStatus(body.outcome)
        now = utc_now()
        details = {
            "reason": body.reason,
            "decided_by": body.decided_by,
        }
        with transaction(current_settings.database_path) as connection:
            task = connection.execute(
                """
                SELECT tasks.*, instances.status AS instance_status
                FROM tasks JOIN instances ON instances.id = tasks.instance_id
                WHERE tasks.id = ?
                """,
                (task_id,),
            ).fetchone()
            if task is None:
                raise HTTPException(status_code=404, detail="Task not found")
            if task["status"] != TaskStatus.PENDING.value:
                if (
                    task["status"] == TaskStatus.COMPLETED.value
                    and task["outcome"] == new_status.value
                    and task["reason"] == body.reason
                    and task["decided_by"] == body.decided_by
                ):
                    return TaskResponse(
                        id=task_id,
                        instance_id=task["instance_id"],
                        role=task["role"],
                        status=TaskStatus.COMPLETED,
                        created_at=task["created_at"],
                        completed_at=task["completed_at"],
                    )
                raise HTTPException(status_code=409, detail="Task is already completed")

            old_status = ProcessStatus(task["instance_status"])
            if new_status not in ALLOWED_TRANSITIONS.get(old_status, set()):
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Transition from {old_status.value} to {new_status.value} is not allowed"
                    ),
                )
            connection.execute(
                """
                UPDATE tasks
                SET status = ?, completed_at = ?, outcome = ?, reason = ?, decided_by = ?
                WHERE id = ?
                """,
                (
                    TaskStatus.COMPLETED.value,
                    now,
                    new_status.value,
                    body.reason,
                    body.decided_by,
                    task_id,
                ),
            )
            connection.execute(
                "UPDATE instances SET status = ?, updated_at = ? WHERE id = ?",
                (new_status.value, now, task["instance_id"]),
            )
            cursor = connection.execute(
                """
                INSERT INTO history(
                    instance_id, from_status, to_status, event_type, details, occurred_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    task["instance_id"],
                    old_status.value,
                    new_status.value,
                    "status_changed",
                    json.dumps(details),
                    now,
                ),
            )
            event_id = cursor.lastrowid

        await dispatch_webhooks(
            current_settings,
            event_id,
            task["instance_id"],
            new_status,
            now,
        )
        return TaskResponse(
            id=task_id,
            instance_id=task["instance_id"],
            role=task["role"],
            status=TaskStatus.COMPLETED,
            created_at=task["created_at"],
            completed_at=now,
        )

    return app


async def dispatch_webhooks(
    settings: MockSettings,
    event_id: int,
    instance_id: str,
    new_status: ProcessStatus,
    occurred_at: str,
) -> None:
    if not settings.webhook_urls:
        return

    payload = {
        "event": "instance.status_changed",
        "event_id": event_id,
        "instance_id": instance_id,
        "status": new_status.value,
        "occurred_at": occurred_at,
    }
    async with httpx.AsyncClient(timeout=5) as client:
        for url in settings.webhook_urls:
            delivered = False
            http_status: int | None = None
            error: str | None = None
            try:
                response = await client.post(url, json=payload)
                http_status = response.status_code
                delivered = response.is_success
                if not delivered:
                    error = f"HTTP {response.status_code}"
            except httpx.HTTPError as exc:
                error = type(exc).__name__
            if error is not None:
                logger.warning(
                    "Webhook delivery failed for event %s: %s",
                    event_id,
                    error,
                )
            with transaction(settings.database_path) as connection:
                connection.execute(
                    """
                    INSERT INTO webhook_deliveries(
                        event_id, delivered, http_status, error, attempted_at
                    ) VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        event_id,
                        int(delivered),
                        http_status,
                        error,
                        utc_now(),
                    ),
                )


app = create_app()
