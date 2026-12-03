from __future__ import annotations

import asyncio
import math
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

import httpx
import typer
from pydantic import BaseModel, ConfigDict, ValidationError

from app.clients.mock_services import MockFxClient, MockScreeningClient, MockServicesAPIError
from app.clients.sydle import MockSydleClient, SydleAPIError, SydleClient
from app.domain.models import Applicant, ComplianceDecision, DecisionStatus, Document
from app.services.onboarding import OnboardingInputError, OnboardingService
from mock_sydle.schemas import COMPLIANCE_ROLE, InstanceResponse, TaskResponse, TaskStatus

DEFAULT_BASE_URL = "http://127.0.0.1:8000"

cli = typer.Typer(no_args_is_help=True, help="Ferramentas de onboarding KYC/AML.")
onboard_cli = typer.Typer(no_args_is_help=True, help="Comandos de onboarding.")
compliance_cli = typer.Typer(no_args_is_help=True, help="Comandos de compliance.")
cli.add_typer(onboard_cli, name="onboard")
cli.add_typer(compliance_cli, name="compliance")


class SubmitPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    applicant: Applicant
    documents: list[Document]


class CommandError(Exception):
    pass


def _client_settings() -> tuple[str, str, str]:
    return (
        os.getenv("SYDLE_BASE_URL", DEFAULT_BASE_URL),
        os.getenv("MOCK_SYDLE_CLIENT_ID", "demo-client"),
        os.getenv("MOCK_SYDLE_CLIENT_SECRET", "demo-secret"),
    )


def _mock_services_base_url() -> str:
    sydle_base_url, _, _ = _client_settings()
    return os.getenv("MOCK_SERVICES_BASE_URL", sydle_base_url)


def _validation_summary(error: ValidationError) -> str:
    issues = []
    for issue in error.errors(include_input=False):
        location = ".".join(str(part) for part in issue["loc"])
        issues.append(f"{location}: {issue['msg']}")
    return "; ".join(issues)


def _report_error(message: str, *, exit_code: int = 1) -> None:
    typer.echo(f"Erro: {message}", err=True)
    raise typer.Exit(code=exit_code)


def _run(command) -> None:
    try:
        asyncio.run(command)
    except CommandError as error:
        _report_error(str(error))
    except OnboardingInputError as error:
        _report_error(str(error))
    except SydleAPIError as error:
        _report_error(f"API Sydle respondeu HTTP {error.status_code} em {error.endpoint}.")
    except MockServicesAPIError as error:
        _report_error(f"Serviço auxiliar respondeu HTTP {error.status_code} em {error.endpoint}.")
    except httpx.RequestError as error:
        _report_error(f"Não foi possível conectar ao servidor local: {error}.")
    except ValidationError as error:
        _report_error(_validation_summary(error))


def _new_sydle_client(http_client: httpx.AsyncClient) -> SydleClient:
    base_url, client_id, client_secret = _client_settings()
    return MockSydleClient(
        base_url,
        client_id,
        client_secret,
        http_client=http_client,
    )


def _show_instance(instance: InstanceResponse) -> None:
    typer.echo(f"Processo: {instance.id}")
    typer.echo(f"Estado: {instance.status.value}")
    risk = instance.data.get("risk_assessment")
    if isinstance(risk, dict):
        typer.echo(f"Risco: {risk.get('score', '?')}/100 ({risk.get('level', 'desconhecido')})")
    decision = instance.data.get("decision")
    if isinstance(decision, dict):
        typer.echo(
            f"Decisão: {decision.get('status', 'desconhecida')} — {decision.get('reason', '')}"
        )


@onboard_cli.command("submit")
def onboard_submit(
    input_file: Annotated[
        Path,
        typer.Option(
            "--input",
            exists=True,
            dir_okay=False,
            readable=True,
            help="Arquivo JSON com applicant e documents.",
        ),
    ],
    idempotency_key: Annotated[
        str,
        typer.Option("--idempotency-key", help="Chave única para esta solicitação."),
    ],
) -> None:
    try:
        payload = SubmitPayload.model_validate_json(input_file.read_text(encoding="utf-8"))
    except OSError as error:
        _report_error(f"Não foi possível ler {input_file}: {error}.", exit_code=2)
    except ValidationError as error:
        _report_error(
            f"JSON inválido para onboarding: {_validation_summary(error)}",
            exit_code=2,
        )

    _run(_submit(payload, idempotency_key))


async def _submit(payload: SubmitPayload, idempotency_key: str) -> None:
    services_base_url = _mock_services_base_url()
    async with httpx.AsyncClient(timeout=10) as http_client:
        service = OnboardingService(
            sydle_client=_new_sydle_client(http_client),
            screening_client=MockScreeningClient(services_base_url, http_client),
            fx_client=MockFxClient(services_base_url, http_client),
        )
        result = await service.submit(
            payload.applicant,
            payload.documents,
            idempotency_key=idempotency_key,
        )
    _show_instance(result.instance)


@onboard_cli.command("status")
def onboard_status(instance_id: Annotated[str, typer.Argument(help="ID do processo.")]) -> None:
    _run(_show_status(instance_id))


async def _show_status(instance_id: str) -> None:
    async with httpx.AsyncClient(timeout=10) as http_client:
        instance = await _new_sydle_client(http_client).get_instance(instance_id)
    _show_instance(instance)


def _utc_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _elapsed_since(created_at: datetime, now: datetime) -> timedelta:
    return max(_utc_datetime(now) - _utc_datetime(created_at), timedelta())


@compliance_cli.command("queue")
def compliance_queue(
    deadline_hours: Annotated[
        float,
        typer.Option(
            "--deadline-hours",
            help="Prazo antes do alerta de atraso (padrão: 24 horas).",
        ),
    ] = 24,
) -> None:
    if not math.isfinite(deadline_hours) or deadline_hours <= 0:
        _report_error("--deadline-hours deve ser um número finito maior que zero.", exit_code=2)
    _run(_show_queue(deadline_hours))


async def _show_queue(deadline_hours: float) -> None:
    async with httpx.AsyncClient(timeout=10) as http_client:
        tasks = await _new_sydle_client(http_client).get_tasks(role=COMPLIANCE_ROLE)

    if not tasks:
        typer.echo("A fila de compliance não tem tarefas pendentes.")
        return

    now = datetime.now(UTC)
    deadline = timedelta(hours=deadline_hours)
    typer.echo(f"Tarefas pendentes: {len(tasks)} (prazo: {deadline_hours:g}h)")
    for task in tasks:
        age = _elapsed_since(task.created_at, now)
        typer.echo(f"Tarefa: {task.id}")
        typer.echo(f"  Processo: {task.instance_id}")
        typer.echo(f"  Criada em: {_utc_datetime(task.created_at).isoformat()}")
        typer.echo(f"  Aguardando: {_format_duration(age)}")
        if age > deadline:
            typer.echo(f"  ALERTA: revisão atrasada há {_format_duration(age - deadline)}.")
        else:
            typer.echo(f"  Dentro do prazo: {_format_duration(deadline - age)} restantes.")


def _format_duration(duration: timedelta) -> str:
    total_seconds = max(0, int(duration.total_seconds()))
    if total_seconds < 60:
        return f"{total_seconds}s"

    total_minutes = total_seconds // 60
    if total_minutes < 60:
        return f"{total_minutes}min"

    hours, minutes = divmod(total_minutes, 60)
    if hours < 24:
        return f"{hours}h {minutes}min"

    days, remaining_hours = divmod(hours, 24)
    return f"{days}d {remaining_hours}h"


@compliance_cli.command("decide")
def compliance_decide(
    task_id: Annotated[str, typer.Argument(help="ID da tarefa de compliance.")],
    decision: Annotated[
        Literal["approved", "rejected"],
        typer.Option("--decision", help="Decisão final: approved ou rejected."),
    ],
    reason: Annotated[str, typer.Option("--reason")],
    decided_by: Annotated[str, typer.Option("--decided-by")],
) -> None:
    _run(_decide(task_id, decision, reason, decided_by))


async def _report_completed_task(
    client: SydleClient,
    tasks: list[TaskResponse],
    task_id: str,
    requested_decision: str,
) -> bool:
    task = next((item for item in tasks if item.id == task_id), None)
    if task is None:
        return False

    instance = await client.get_instance(task.instance_id)
    if instance.status.value == requested_decision:
        typer.echo(
            f"A tarefa já foi concluída como {instance.status.value}. Nenhuma alteração foi feita."
        )
    else:
        typer.echo(
            f"A tarefa já foi concluída e o processo está em {instance.status.value}. "
            f"Não é possível alterar a decisão para {requested_decision}."
        )
    return True


async def _decide(
    task_id: str,
    outcome: str,
    reason: str,
    decided_by: str,
) -> None:
    async with httpx.AsyncClient(timeout=10) as http_client:
        client = _new_sydle_client(http_client)
        pending_tasks = await client.get_tasks(
            role=COMPLIANCE_ROLE,
            task_status=TaskStatus.PENDING,
        )
        task = next((item for item in pending_tasks if item.id == task_id), None)
        if task is None:
            completed_tasks = await client.get_tasks(
                role=COMPLIANCE_ROLE,
                task_status=TaskStatus.COMPLETED,
            )
            if await _report_completed_task(client, completed_tasks, task_id, outcome):
                return
            raise CommandError(f"Tarefa {task_id} não encontrada na fila pendente ou concluída.")

        decision = ComplianceDecision(
            status=DecisionStatus(outcome),
            reason=reason,
            decided_by=decided_by,
        )
        try:
            await client.complete_task(task_id, decision)
        except SydleAPIError as error:
            if error.status_code != 409:
                raise
            completed_tasks = await client.get_tasks(
                role=COMPLIANCE_ROLE,
                task_status=TaskStatus.COMPLETED,
            )
            if await _report_completed_task(client, completed_tasks, task_id, outcome):
                return
            raise

        instance = await client.get_instance(task.instance_id)
    typer.echo(f"Decisão registrada: {instance.status.value}.")
    typer.echo(f"Processo: {instance.id}")


def onboard_entrypoint() -> None:
    onboard_cli()


def compliance_entrypoint() -> None:
    compliance_cli()


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
