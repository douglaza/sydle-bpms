from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from typer.testing import CliRunner

import app.cli as cli
from app.domain.models import ComplianceDecision, DecisionStatus
from mock_sydle.schemas import InstanceResponse, ProcessStatus, TaskResponse, TaskStatus

runner = CliRunner()


def test_mock_services_url_can_be_configured_separately(monkeypatch):
    monkeypatch.setenv("SYDLE_BASE_URL", "http://sydle.test")
    monkeypatch.setenv("MOCK_SERVICES_BASE_URL", "http://services.test")

    assert cli._mock_services_base_url() == "http://services.test"


def test_mock_services_url_defaults_to_sydle_url(monkeypatch):
    monkeypatch.setenv("SYDLE_BASE_URL", "http://sydle.test")
    monkeypatch.delenv("MOCK_SERVICES_BASE_URL", raising=False)

    assert cli._mock_services_base_url() == "http://sydle.test"


def make_task(*, status=TaskStatus.PENDING, created_at=None):
    return TaskResponse(
        id="task-001",
        instance_id="instance-001",
        role="compliance_analyst",
        status=status,
        created_at=created_at or datetime.now(UTC),
    )


def make_instance(status=ProcessStatus.IN_REVIEW):
    return InstanceResponse(
        id="instance-001",
        process_key="account_onboarding",
        status=status,
        data={
            "risk_assessment": {"score": 50, "level": "medium"},
            "decision": {"status": "manual_review", "reason": "Requires review"},
        },
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )


class FakeSydleClient:
    def __init__(self, *, pending=None, completed=None, instance=None):
        self.pending = pending or []
        self.completed = completed or []
        self.instance = instance or make_instance()
        self.completed_decisions: list[ComplianceDecision] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def get_tasks(self, *, role, task_status=TaskStatus.PENDING):
        return self.pending if task_status == TaskStatus.PENDING else self.completed

    async def get_instance(self, _instance_id):
        return self.instance

    async def complete_task(self, _task_id, decision):
        self.completed_decisions.append(decision)
        self.instance.status = ProcessStatus(decision.status.value)
        return make_task(status=TaskStatus.COMPLETED)


def patch_client(monkeypatch, client):
    monkeypatch.setattr(cli, "_new_sydle_client", lambda _http_client: client)


def test_compliance_queue_alerts_when_task_exceeds_configured_deadline(monkeypatch):
    task = make_task(created_at=datetime.now(UTC) - timedelta(minutes=2))
    patch_client(monkeypatch, FakeSydleClient(pending=[task]))

    result = runner.invoke(cli.compliance_cli, ["queue", "--deadline-hours", "0.01"])

    assert result.exit_code == 0
    assert "Tarefas pendentes: 1" in result.output
    assert "ALERTA: revisão atrasada há 1min." in result.output


def test_compliance_queue_rejects_non_positive_deadlines():
    result = runner.invoke(cli.compliance_cli, ["queue", "--deadline-hours", "0"])

    assert result.exit_code == 2
    assert "--deadline-hours deve ser um número finito maior que zero" in result.output


def test_compliance_decide_explains_when_completed_decision_cannot_change(monkeypatch):
    client = FakeSydleClient(
        completed=[make_task(status=TaskStatus.COMPLETED)],
        instance=make_instance(ProcessStatus.APPROVED),
    )
    patch_client(monkeypatch, client)

    result = runner.invoke(
        cli.compliance_cli,
        [
            "decide",
            "task-001",
            "--decision",
            "rejected",
            "--reason",
            "Documentos inconsistentes",
            "--decided-by",
            "analyst-001",
        ],
    )

    assert result.exit_code == 0
    assert "processo está em approved" in result.output
    assert "Não é possível alterar a decisão para rejected" in result.output
    assert client.completed_decisions == []


def test_compliance_decide_completes_pending_task(monkeypatch):
    client = FakeSydleClient(pending=[make_task()])
    patch_client(monkeypatch, client)

    result = runner.invoke(
        cli.compliance_cli,
        [
            "decide",
            "task-001",
            "--decision",
            "approved",
            "--reason",
            "Documentos conferidos",
            "--decided-by",
            "analyst-001",
        ],
    )

    assert result.exit_code == 0
    assert "Decisão registrada: approved." in result.output
    assert client.completed_decisions[0].status == DecisionStatus.APPROVED


def test_onboard_submit_validates_json_and_preserves_idempotency_key(
    tmp_path,
    monkeypatch,
):
    input_file = tmp_path / "application.json"
    input_file.write_text(
        json.dumps(
            {
                "applicant": {
                    "full_name": "Rafael Nascimento",
                    "date_of_birth": "1990-04-15",
                    "nationality": "KP",
                    "residence_country": "KP",
                    "tax_id": "KP-123456",
                    "income": 3000000,
                    "income_currency": "KPW",
                    "occupation": "Engineer",
                },
                "documents": [
                    {
                        "document_type": "passport",
                        "document_number": "P-12345",
                        "issuing_country": "KP",
                        "issue_date": "2020-01-01",
                        "expiry_date": "2030-12-31",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    captured = {}

    class FakeService:
        def __init__(self, **_kwargs):
            pass

        async def submit(self, applicant, documents, *, idempotency_key):
            captured["applicant"] = applicant
            captured["documents"] = documents
            captured["idempotency_key"] = idempotency_key
            instance = make_instance()
            return SimpleNamespace(instance=instance)

    monkeypatch.setattr(cli, "OnboardingService", FakeService)

    result = runner.invoke(
        cli.onboard_cli,
        [
            "submit",
            "--input",
            str(input_file),
            "--idempotency-key",
            "cli-test-request",
        ],
    )

    assert result.exit_code == 0
    assert "instance-001" in result.output
    assert captured["applicant"].full_name == "Rafael Nascimento"
    assert len(captured["documents"]) == 1
    assert captured["idempotency_key"] == "cli-test-request"


def test_onboard_submit_reports_invalid_json_schema_without_echoing_input(tmp_path):
    input_file = tmp_path / "invalid.json"
    input_file.write_text('{"applicant": {"tax_id": "PRIVATE-ID"}}', encoding="utf-8")

    result = runner.invoke(
        cli.onboard_cli,
        [
            "submit",
            "--input",
            str(input_file),
            "--idempotency-key",
            "cli-invalid-request",
        ],
    )

    assert result.exit_code == 2
    assert "JSON inválido para onboarding" in result.output
    assert "PRIVATE-ID" not in result.output
