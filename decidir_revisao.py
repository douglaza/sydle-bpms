import asyncio

from app.clients.sydle import MockSydleClient
from app.domain.models import ComplianceDecision, DecisionStatus
from mock_sydle.schemas import ProcessStatus

BASE_URL = "http://127.0.0.1:8000"
CLIENT_ID = "demo-client"
CLIENT_SECRET = "demo-secret"
INSTANCE_ID = "e77a87a7-04d5-485e-81e0-a8f08a03cb43"


async def main():
    async with MockSydleClient(BASE_URL, CLIENT_ID, CLIENT_SECRET) as sydle:
        instance = await sydle.get_instance(INSTANCE_ID)
        if instance.status != ProcessStatus.IN_REVIEW:
            status_labels = {
                ProcessStatus.APPROVED: "aprovado",
                ProcessStatus.REJECTED: "rejeitado",
            }
            print(
                f"Este processo já está {status_labels[instance.status]}. "
                "Nenhuma alteração foi feita: decisões concluídas não podem ser alteradas."
            )
            return

        pending_tasks = await sydle.get_tasks(role="compliance_analyst")
        task = next(
            (item for item in pending_tasks if item.instance_id == INSTANCE_ID),
            None,
        )
        if task is None:
            raise RuntimeError(
                "O processo está em revisão, mas não há tarefa pendente para ele. "
                "Verifique a fila de tarefas no Sydle."
            )

        await sydle.complete_task(
            task.id,
            ComplianceDecision(
                status=DecisionStatus.REJECTED,
                reason="Reviewed by compliance analyst",
                decided_by="analyst-001",
            ),
        )
        updated = await sydle.get_instance(INSTANCE_ID)
        print(f"Estado após revisão: {updated.status.value}")


if __name__ == "__main__":
    asyncio.run(main())
