from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from app.api.auth import DemoUser, require_roles
from app.api.dependencies import ApiClients, get_clients
from app.api.routes import _application_detail, compliance_tasks

router = APIRouter(include_in_schema=False)
ANY_DEMO_USER = require_roles("applicant", "analyst")
DEMO_ANALYST = require_roles("analyst")


@router.get("/", response_class=HTMLResponse)
async def home(
    request: Request,
    user: Annotated[DemoUser, Depends(ANY_DEMO_USER)],
) -> HTMLResponse:
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="home.html",
        context={"user": user},
    )


@router.get("/compliance", response_class=HTMLResponse)
async def compliance_page(
    request: Request,
    user: Annotated[DemoUser, Depends(DEMO_ANALYST)],
) -> HTMLResponse:
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="compliance.html",
        context={"user": user},
    )


@router.get("/applications/{instance_id}/view", response_class=HTMLResponse)
async def application_page(
    instance_id: str,
    request: Request,
    clients: Annotated[ApiClients, Depends(get_clients)],
    user: Annotated[DemoUser, Depends(ANY_DEMO_USER)],
) -> HTMLResponse:
    detail = await _application_detail(instance_id, clients)
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="application.html",
        context={"user": user, "application": detail},
    )


@router.get("/ui/applications/{instance_id}/detail", response_class=HTMLResponse)
async def application_detail_fragment(
    instance_id: str,
    request: Request,
    clients: Annotated[ApiClients, Depends(get_clients)],
    _: Annotated[DemoUser, Depends(ANY_DEMO_USER)],
) -> HTMLResponse:
    detail = await _application_detail(instance_id, clients)
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="application_fragment.html",
        context={"application": detail},
    )


@router.get("/ui/compliance/tasks", response_class=HTMLResponse)
async def compliance_tasks_fragment(
    request: Request,
    clients: Annotated[ApiClients, Depends(get_clients)],
    _: Annotated[DemoUser, Depends(DEMO_ANALYST)],
) -> HTMLResponse:
    tasks = await compliance_tasks(clients, _)
    return request.app.state.templates.TemplateResponse(
        request=request,
        name="compliance_tasks_fragment.html",
        context={"tasks": tasks},
    )
