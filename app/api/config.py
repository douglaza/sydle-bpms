from __future__ import annotations

import os

from pydantic import BaseModel, Field


class ApiSettings(BaseModel):
    sydle_base_url: str = Field(min_length=1)
    services_base_url: str = Field(min_length=1)
    sydle_client_id: str = Field(min_length=1)
    sydle_client_secret: str = Field(min_length=1)
    mock_admin_secret: str = Field(min_length=1)
    applicant_username: str = Field(min_length=1)
    applicant_password: str = Field(min_length=1)
    analyst_username: str = Field(min_length=1)
    analyst_password: str = Field(min_length=1)

    @classmethod
    def from_env(cls) -> ApiSettings:
        sydle_base_url = os.getenv("SYDLE_BASE_URL", "http://127.0.0.1:8000")
        client_secret = os.getenv("MOCK_SYDLE_CLIENT_SECRET", "demo-secret")
        return cls(
            sydle_base_url=sydle_base_url,
            services_base_url=os.getenv("MOCK_SERVICES_BASE_URL", sydle_base_url),
            sydle_client_id=os.getenv("MOCK_SYDLE_CLIENT_ID", "demo-client"),
            sydle_client_secret=client_secret,
            mock_admin_secret=os.getenv("MOCK_SYDLE_ADMIN_SECRET", client_secret),
            applicant_username=os.getenv("DEMO_APPLICANT_USERNAME", "applicant"),
            applicant_password=os.getenv("DEMO_APPLICANT_PASSWORD", "applicant-demo"),
            analyst_username=os.getenv("DEMO_ANALYST_USERNAME", "analyst"),
            analyst_password=os.getenv("DEMO_ANALYST_PASSWORD", "analyst-demo"),
        )
