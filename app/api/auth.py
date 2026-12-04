from __future__ import annotations

import secrets
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials

security = HTTPBasic()


@dataclass(frozen=True)
class DemoUser:
    username: str
    role: str


def current_user(
    request: Request,
    credentials: Annotated[HTTPBasicCredentials, Depends(security)],
) -> DemoUser:
    settings = request.app.state.settings
    if secrets.compare_digest(credentials.username, settings.applicant_username) and (
        secrets.compare_digest(credentials.password, settings.applicant_password)
    ):
        return DemoUser(username=credentials.username, role="applicant")
    if secrets.compare_digest(credentials.username, settings.analyst_username) and (
        secrets.compare_digest(credentials.password, settings.analyst_password)
    ):
        return DemoUser(username=credentials.username, role="analyst")
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid demonstration credentials",
        headers={"WWW-Authenticate": "Basic"},
    )


def require_roles(*roles: str) -> Callable:
    def dependency(user: Annotated[DemoUser, Depends(current_user)]) -> DemoUser:
        if user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This demonstration profile cannot access this operation",
            )
        return user

    return dependency
