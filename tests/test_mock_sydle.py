import sqlite3
import time
from time import perf_counter

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from pydantic import ValidationError

from mock_sydle.config import MockSettings
from mock_sydle.main import create_app


@pytest.fixture
def settings(tmp_path):
    return MockSettings(
        database_path=tmp_path / "mock.sqlite3",
        client_id="test-client",
        client_secret="test-secret",
        token_ttl_seconds=3600,
        failure_latency_seconds=0.05,
    )


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def issue_token(client):
    response = client.post(
        "/auth/token",
        json={"client_id": "test-client", "client_secret": "test-secret"},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_webhook_configuration_requires_valid_http_url(settings):
    with pytest.raises(ValidationError):
        MockSettings.model_validate(
            {
                **settings.model_dump(),
                "webhook_urls": ["https://hooks.example.test:invalid"],
            }
        )


def create_instance(client, headers):
    return client.post(
        "/processes/account_onboarding/instances",
        headers=headers,
        json={"data": {"applicant": {"full_name": "Ana Silva"}}},
    )


def test_process_lifecycle_persists_history_and_completes_compliance_task(client):
    headers = issue_token(client)
    created = create_instance(client, headers)

    assert created.status_code == 201
    instance = created.json()
    assert instance["process_key"] == "account_onboarding"
    assert instance["status"] == "in_review"
    assert client.get(f"/instances/{instance['id']}", headers=headers).json() == instance

    queue = client.get("/tasks?role=compliance_analyst", headers=headers)
    assert queue.status_code == 200
    assert len(queue.json()) == 1
    task = queue.json()[0]
    assert task["instance_id"] == instance["id"]
    assert task["status"] == "pending"

    completed = client.post(
        f"/tasks/{task['id']}/complete",
        headers=headers,
        json={
            "outcome": "approved",
            "reason": "Documentos conferidos",
            "decided_by": "analyst@example.test",
        },
    )
    assert completed.status_code == 200
    assert completed.json()["status"] == "completed"
    repeated_completion = client.post(
        f"/tasks/{task['id']}/complete",
        headers=headers,
        json={
            "outcome": "approved",
            "reason": "Documentos conferidos",
            "decided_by": "analyst@example.test",
        },
    )
    assert repeated_completion.status_code == 200
    assert client.get(f"/instances/{instance['id']}", headers=headers).json()["status"] == (
        "approved"
    )

    history = client.get(f"/instances/{instance['id']}/history", headers=headers).json()
    assert [event["to_status"] for event in history] == ["in_review", "approved"]
    assert history[1]["from_status"] == "in_review"
    assert history[1]["details"]["decided_by"] == "analyst@example.test"
    assert client.get("/tasks?role=compliance_analyst", headers=headers).json() == []
    assert (
        client.post(
            f"/tasks/{task['id']}/complete",
            headers=headers,
            json={
                "outcome": "rejected",
                "reason": "Already decided",
                "decided_by": "analyst@example.test",
            },
        ).status_code
        == 409
    )


def test_idempotency_key_reuses_process_and_rejects_changed_application(client):
    headers = {
        **issue_token(client),
        "Idempotency-Key": "onboard-request-001",
    }
    original_body = {"data": {"application": {"applicant": {"full_name": "Ana Silva"}}}}
    first = client.post(
        "/processes/account_onboarding/instances",
        headers=headers,
        json=original_body,
    )
    replay = client.post(
        "/processes/account_onboarding/instances",
        headers=headers,
        json=original_body,
    )

    assert first.status_code == 201
    assert replay.status_code == 201
    assert replay.json()["id"] == first.json()["id"]
    assert (
        client.get("/tasks?role=compliance_analyst", headers=headers).json()[0]["instance_id"]
        == first.json()["id"]
    )
    assert (
        len(
            client.get(
                f"/instances/{first.json()['id']}/history",
                headers=headers,
            ).json()
        )
        == 1
    )

    conflict = client.post(
        "/processes/account_onboarding/instances",
        headers=headers,
        json={"data": {"application": {"applicant": {"full_name": "Different Person"}}}},
    )
    assert conflict.status_code == 409


@pytest.mark.parametrize("outcome", ["approved", "rejected"])
def test_task_completion_supports_both_terminal_states(client, outcome):
    headers = issue_token(client)
    instance_id = create_instance(client, headers).json()["id"]
    task = client.get("/tasks", headers=headers).json()[0]

    response = client.post(
        f"/tasks/{task['id']}/complete",
        headers=headers,
        json={"outcome": outcome, "reason": "Reviewed", "decided_by": "analyst"},
    )

    assert response.status_code == 200
    assert client.get(f"/instances/{instance_id}", headers=headers).json()["status"] == outcome


def test_authentication_rejects_bad_credentials_and_missing_token(client):
    bad_credentials = client.post(
        "/auth/token",
        json={"client_id": "test-client", "client_secret": "wrong"},
    )
    assert bad_credentials.status_code == 401
    assert client.get("/tasks").status_code == 401


def test_expired_bearer_token_is_rejected(client, settings):
    headers = issue_token(client)
    with sqlite3.connect(settings.database_path) as connection:
        connection.execute("UPDATE tokens SET expires_at = ?", (time.time() - 1,))

    assert client.get("/tasks", headers=headers).status_code == 401


def test_expiration_failure_mode_returns_unauthorized(client):
    headers = issue_token(client)
    response = client.get("/tasks", headers={**headers, "X-Mock-Failure": "expired_token"})

    assert response.status_code == 401


def test_fault_injection_supports_server_error_and_latency(client):
    headers = issue_token(client)

    failed = client.get("/tasks", headers={**headers, "X-Mock-Failure": "http_500"})
    assert failed.status_code == 500

    started_at = perf_counter()
    delayed = client.get("/tasks", headers={**headers, "X-Mock-Failure": "latency"})
    elapsed = perf_counter() - started_at
    assert delayed.status_code == 200
    assert elapsed >= 0.04

    unsupported = client.get("/tasks", headers={**headers, "X-Mock-Failure": "unknown"})
    assert unsupported.status_code == 400


@respx.mock
def test_webhook_receives_state_changes_and_delivery_is_in_history(settings):
    webhook_url = "https://hooks.example.test/sydle"
    settings.webhook_urls = [webhook_url]
    route = respx.post(webhook_url).mock(return_value=httpx.Response(204))
    with TestClient(create_app(settings)) as client:
        headers = issue_token(client)
        created = create_instance(client, headers)
        instance_id = created.json()["id"]
        task = client.get("/tasks", headers=headers).json()[0]
        client.post(
            f"/tasks/{task['id']}/complete",
            headers=headers,
            json={"outcome": "approved", "reason": "Reviewed", "decided_by": "analyst"},
        )
        history = client.get(f"/instances/{instance_id}/history", headers=headers).json()

    assert route.call_count == 2
    assert [event["to_status"] for event in history] == ["in_review", "approved"]
    for event in history:
        delivery = event["webhook_deliveries"][0]
        assert delivery["delivered"] is True
        assert delivery["http_status"] == 204
        assert delivery["error"] is None


@respx.mock
def test_failed_webhook_is_recorded_without_rolling_back_instance(settings):
    webhook_url = "https://hooks.example.test/unavailable"
    settings.webhook_urls = [webhook_url]
    respx.post(webhook_url).mock(return_value=httpx.Response(503))
    with TestClient(create_app(settings)) as client:
        headers = issue_token(client)
        created = create_instance(client, headers)
        history = client.get(
            f"/instances/{created.json()['id']}/history",
            headers=headers,
        ).json()

    assert created.status_code == 201
    assert history[0]["webhook_deliveries"][0]["delivered"] is False
    assert history[0]["webhook_deliveries"][0]["http_status"] == 503
    assert history[0]["webhook_deliveries"][0]["error"] == "HTTP 503"


def test_database_survives_app_restart(settings):
    with TestClient(create_app(settings)) as first_client:
        headers = issue_token(first_client)
        created = create_instance(first_client, headers)
        instance_id = created.json()["id"]

    with TestClient(create_app(settings)) as second_client:
        response = second_client.get(f"/instances/{instance_id}", headers=headers)

    assert response.status_code == 200
    assert response.json()["id"] == instance_id
