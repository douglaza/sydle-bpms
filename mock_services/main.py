from __future__ import annotations

from fastapi import FastAPI

from mock_services.config import MockServicesSettings
from mock_services.fx import router as fx_router
from mock_services.screening import router as screening_router


def create_app(settings: MockServicesSettings | None = None) -> FastAPI:
    configured = settings or MockServicesSettings.from_env()
    app = FastAPI(
        title="Mock auxiliary services",
        description="Local mock APIs for sanctions/PEP screening and currency conversion.",
        version="0.1.0",
    )
    app.state.settings = configured
    app.include_router(screening_router)
    app.include_router(fx_router)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
