from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.config import ApiSettings
from app.api.main import create_app as create_application_api
from mock_services.config import MockServicesSettings
from mock_services.main import create_app as create_mock_services_api
from mock_sydle.config import MockSettings
from mock_sydle.database import initialize_database, transaction
from mock_sydle.main import create_app as create_mock_sydle_api

APPLICANT_AUTH = ("applicant", "applicant-demo")
ANALYST_AUTH = ("analyst", "analyst-demo")


def application_payload(*, name="Elena Costa", pep=False):
    return {
        "applicant": {
            "full_name": name,
            "date_of_birth": "1987-06-12",
            "nationality": "BR",
            "residence_country": "BR",
            "tax_id": "DEMO-BR-123456",
            "income": 5000,
            "income_currency": "BRL",
            "occupation": "Teacher",
            "is_pep": pep,
        },
        "documents": [
            {
                "document_type": "CPF",
                "document_number": "DEMO-CPF-12345",
                "issuing_country": "BR",
                "issue_date": "2020-01-01",
                "expiry_date": "2030-12-31",
            }
        ],
    }


@pytest.fixture
def api_setup(tmp_path):
    database_path = tmp_path / "mock.sqlite3"
    mock_settings = MockSettings(
        database_path=database_path,
        client_id="api-test-client",
        client_secret="api-test-secret",
        token_ttl_seconds=3600,
        failure_latency_seconds=0,
    )
    mock_sydle = create_mock_sydle_api(mock_settings)
    mock_services = create_mock_services_api(MockServicesSettings())
    initialize_database(database_path)
    settings = ApiSettings(
        sydle_base_url="http://sydle.test",
        services_base_url="http://services.test",
        sydle_client_id="api-test-client",
        sydle_client_secret="api-test-secret",
        mock_admin_secret="api-test-secret",
        applicant_username=APPLICANT_AUTH[0],
        applicant_password=APPLICANT_AUTH[1],
        analyst_username=ANALYST_AUTH[0],
        analyst_password=ANALYST_AUTH[1],
    )
    app = create_application_api(
        settings,
        sydle_transport=httpx.ASGITransport(app=mock_sydle),
        services_transport=httpx.ASGITransport(app=mock_services),
    )
    with TestClient(app) as client:
        yield client, database_path


def test_countries_and_currencies_require_demo_authentication(api_setup):
    client, _ = api_setup

    assert client.get("/countries").status_code == 401
    countries = client.get("/countries", auth=APPLICANT_AUTH)
    currencies = client.get("/currencies", auth=APPLICANT_AUTH)

    assert countries.status_code == 200
    brazil = next(country for country in countries.json() if country["code"] == "BR")
    assert "CPF" in brazil["accepted_documents"]
    assert currencies.json() == sorted(currencies.json())
    assert "GBP" in currencies.json()


def test_application_submission_detail_and_tax_identifier_masking(api_setup):
    client, _ = api_setup
    payload = application_payload()
    submitted = client.post(
        "/applications",
        json=payload,
        headers={"Idempotency-Key": "api-low-risk-001"},
        auth=APPLICANT_AUTH,
    )

    assert submitted.status_code == 201
    response = submitted.json()
    assert response["status"] == "approved"
    assert response["risk_assessment"]["score"] == 10
    assert response["risk_assessment"]["factors"][0] == {"key": "country", "points": 10}
    assert (
        client.get(
            f"/applications/{response['id']}",
            auth=APPLICANT_AUTH,
        ).status_code
        == 200
    )

    detail = client.get(f"/applications/{response['id']}", auth=APPLICANT_AUTH)
    body = detail.json()
    assert body["applicant"]["tax_id"] == "**********3456"
    assert payload["applicant"]["tax_id"] not in detail.text
    assert body["decision"]["status"] == "approved"
    assert body["history"][-1]["details"]["decided_by"] == "system"
    assert [step["key"] for step in body["timeline"]] == [
        "application",
        "documents",
        "aml",
        "risk",
        "decision",
    ]


def test_idempotency_reuses_application_and_rejects_changed_payload(api_setup):
    client, _ = api_setup
    headers = {"Idempotency-Key": "same-request-001"}
    first = client.post(
        "/applications",
        json=application_payload(),
        headers=headers,
        auth=APPLICANT_AUTH,
    )
    replay = client.post(
        "/applications",
        json=application_payload(),
        headers=headers,
        auth=APPLICANT_AUTH,
    )
    conflict = client.post(
        "/applications",
        json=application_payload(name="A different person"),
        headers=headers,
        auth=APPLICANT_AUTH,
    )

    assert first.status_code == replay.status_code == 201
    assert first.json()["id"] == replay.json()["id"]
    assert conflict.status_code == 409


def test_analyst_queue_decision_and_role_separation(api_setup):
    client, _ = api_setup
    created = client.post(
        "/applications",
        json=application_payload(pep=True),
        headers={"Idempotency-Key": "api-pep-001"},
        auth=APPLICANT_AUTH,
    )
    assert created.json()["status"] == "in_review"
    assert client.get("/compliance/tasks", auth=APPLICANT_AUTH).status_code == 403

    queue = client.get("/compliance/tasks", auth=ANALYST_AUTH)
    assert queue.status_code == 200
    task = queue.json()[0]
    assert task["risk_level"] == "medium"
    assert task["overdue"] is False

    denied = client.post(
        f"/compliance/tasks/{task['id']}/decision",
        json={"decision": "approved", "reason": "Reviewed"},
        auth=APPLICANT_AUTH,
    )
    decided = client.post(
        f"/compliance/tasks/{task['id']}/decision",
        json={"decision": "approved", "reason": "Documents verified"},
        auth=ANALYST_AUTH,
    )

    assert denied.status_code == 403
    assert decided.status_code == 200
    assert decided.json()["status"] == "approved"
    assert decided.json()["decision"]["decided_by"] == ANALYST_AUTH[0]
    assert client.get("/compliance/tasks", auth=ANALYST_AUTH).json() == []


def test_compliance_queue_marks_task_over_24_hours_overdue(api_setup):
    client, database_path = api_setup
    created = client.post(
        "/applications",
        json=application_payload(pep=True),
        headers={"Idempotency-Key": "api-overdue-001"},
        auth=APPLICANT_AUTH,
    )
    assert created.status_code == 201
    with transaction(database_path) as connection:
        connection.execute(
            "UPDATE tasks SET created_at = ? WHERE instance_id = ?",
            ((datetime.now(UTC) - timedelta(hours=25)).isoformat(), created.json()["id"]),
        )

    response = client.get("/compliance/tasks", auth=ANALYST_AUTH)

    assert response.status_code == 200
    assert response.json()[0]["overdue"] is True
    assert response.json()[0]["elapsed_seconds"] >= 24 * 60 * 60


def test_mock_failure_panel_queues_one_transient_error_and_client_retries(api_setup):
    client, _ = api_setup
    assert client.get("/demo/mock/failure-mode", auth=APPLICANT_AUTH).status_code == 403

    mode = client.put(
        "/demo/mock/failure-mode",
        json={"failure_mode": "http_500_once"},
        auth=ANALYST_AUTH,
    )
    assert mode.status_code == 200
    assert mode.json()["one_time_failures_remaining"] == 1

    submitted = client.post(
        "/applications",
        json=application_payload(),
        headers={"Idempotency-Key": "api-retry-001"},
        auth=APPLICANT_AUTH,
    )
    state = client.get("/demo/mock/failure-mode", auth=ANALYST_AUTH)
    replay = client.post(
        "/applications",
        json=application_payload(),
        headers={"Idempotency-Key": "api-retry-001"},
        auth=APPLICANT_AUTH,
    )

    assert submitted.status_code == 201
    assert submitted.json()["status"] == "approved"
    assert state.json()["one_time_failures_remaining"] == 0
    assert replay.status_code == 201
    assert replay.json()["id"] == submitted.json()["id"]


def test_api_serves_browser_pages_and_static_assets(api_setup):
    client, _ = api_setup

    home = client.get("/", auth=APPLICANT_AUTH)
    analyst_home = client.get("/", auth=ANALYST_AUTH)
    compliance = client.get("/compliance", auth=ANALYST_AUTH)
    forbidden_compliance = client.get("/compliance", auth=APPLICANT_AUTH)
    stylesheet = client.get("/static/styles.css", auth=APPLICANT_AUTH)

    assert home.status_code == 200
    assert "DEMONSTRATION ONLY" in home.text
    assert "New account application" in home.text
    assert analyst_home.status_code == 200
    assert compliance.status_code == 200
    assert "Mock Sydle controls" in compliance.text
    assert forbidden_compliance.status_code == 403
    assert stylesheet.status_code == 200
    assert "font-family" in stylesheet.text
