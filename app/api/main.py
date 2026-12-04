from __future__ import annotations

from html import escape
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.config import ApiSettings
from app.api.routes import router as api_router
from app.api.ui import router as ui_router
from app.clients.mock_services import MockServicesAPIError
from app.clients.sydle import SydleAPIError
from app.services.onboarding import OnboardingInputError

API_DIR = Path(__file__).parent


def create_app(
    settings: ApiSettings | None = None,
    *,
    sydle_transport: httpx.AsyncBaseTransport | None = None,
    services_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    app = FastAPI(
        title="Onboarding demonstration API",
        description="Thin HTTP and web interface over the existing onboarding service.",
        version="0.1.0",
    )
    app.state.settings = settings or ApiSettings.from_env()
    app.state.sydle_transport = sydle_transport
    app.state.services_transport = services_transport
    app.state.templates = Jinja2Templates(directory=str(API_DIR / "templates"))
    app.mount("/static", StaticFiles(directory=str(API_DIR / "static")), name="static")
    app.include_router(api_router)
    app.include_router(ui_router)

    @app.exception_handler(OnboardingInputError)
    async def onboarding_input_error_handler(
        _: Request,
        error: OnboardingInputError,
    ) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(error)})

    @app.exception_handler(SydleAPIError)
    async def sydle_error_handler(_: Request, error: SydleAPIError) -> JSONResponse:
        return JSONResponse(
            status_code=error.status_code if 400 <= error.status_code < 500 else 502,
            content={"detail": f"Sydle mock returned HTTP {error.status_code}."},
        )

    @app.exception_handler(MockServicesAPIError)
    async def services_error_handler(
        _: Request,
        error: MockServicesAPIError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=502,
            content={"detail": f"Auxiliary service returned HTTP {error.status_code}."},
        )

    @app.exception_handler(httpx.RequestError)
    async def connection_error_handler(_: Request, error: httpx.RequestError) -> JSONResponse:
        return JSONResponse(
            status_code=502,
            content={"detail": f"Could not connect to a configured service: {error}"},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(
        request: Request,
        error: StarletteHTTPException,
    ):
        if (
            request.url.path.startswith("/api/")
            or request.url.path
            in {
                "/applications",
                "/countries",
                "/currencies",
            }
            or request.url.path.startswith(("/applications/", "/compliance/tasks", "/demo/"))
        ):
            return JSONResponse(
                status_code=error.status_code,
                content={"detail": error.detail},
                headers=error.headers,
            )
        return HTMLResponse(
            content=(
                f"<!doctype html><html lang='en'><title>Error</title>"
                f"<body><main><h1>{error.status_code}</h1><p>{escape(str(error.detail))}</p>"
                "<a href='/'>Return to application</a></main></body></html>"
            ),
            status_code=error.status_code,
            headers=error.headers,
        )

    return app


app = create_app()
