from __future__ import annotations

import os

from pydantic import BaseModel, Field


class MockServicesSettings(BaseModel):
    fx_max_variation_percent: float = Field(default=0, ge=0, le=20)

    @classmethod
    def from_env(cls) -> MockServicesSettings:
        return cls(
            fx_max_variation_percent=float(os.getenv("MOCK_FX_MAX_VARIATION_PERCENT", "0")),
        )
