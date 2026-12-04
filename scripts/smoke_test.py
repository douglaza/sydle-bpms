from __future__ import annotations

import base64
import json
import os
import time
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4


def _required_url(name: str) -> str:
    value = os.environ.get(name, "").rstrip("/")
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise RuntimeError(f"{name} must be an absolute HTTP or HTTPS URL.")
    return value


def _request_json(
    url: str,
    *,
    payload: dict | None = None,
    credentials: tuple[str, str] | None = None,
    idempotency_key: str | None = None,
) -> tuple[int, dict]:
    headers = {"Accept": "application/json"}
    body = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode("utf-8")
    if credentials is not None:
        encoded = base64.b64encode(f"{credentials[0]}:{credentials[1]}".encode()).decode()
        headers["Authorization"] = f"Basic {encoded}"
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key

    request = Request(url, data=body, headers=headers, method="POST" if body else "GET")
    try:
        with urlopen(request, timeout=15) as response:
            return response.status, json.loads(response.read())
    except URLError as error:
        status = getattr(error, "code", None)
        if status is not None:
            raise RuntimeError(f"Smoke-test endpoint returned HTTP {status}.") from error
        raise RuntimeError("Could not connect to a configured smoke-test endpoint.") from error
    except TimeoutError as error:
        raise RuntimeError("A configured smoke-test endpoint timed out.") from error


def _wait_for_health(label: str, url: str, deadline: float) -> None:
    last_error: RuntimeError | None = None
    while time.monotonic() < deadline:
        try:
            _request_json(f"{url}/health")
            print(f"{label}: healthy")
            return
        except RuntimeError as error:
            last_error = error
            time.sleep(5)
    raise RuntimeError(
        f"{label} did not become healthy before the smoke-test timeout."
    ) from last_error


def run_smoke_test() -> None:
    api_url = _required_url("DEMO_API_URL")
    sydle_url = _required_url("DEMO_SYDLE_URL")
    services_url = _required_url("DEMO_SERVICES_URL")
    username = os.environ.get("DEMO_APPLICANT_USERNAME", "")
    password = os.environ.get("DEMO_APPLICANT_PASSWORD", "")
    if not username or not password:
        raise RuntimeError("DEMO_APPLICANT_USERNAME and DEMO_APPLICANT_PASSWORD are required.")

    deadline = time.monotonic() + 300
    _wait_for_health("Application API", api_url, deadline)
    _wait_for_health("Sydle mock", sydle_url, deadline)
    _wait_for_health("Auxiliary mock services", services_url, deadline)

    credentials = (username, password)
    _, scenarios = _request_json(f"{api_url}/demo/scenarios", credentials=credentials)
    application = scenarios["low_risk"]["application"]
    _, result = _request_json(
        f"{api_url}/applications",
        payload=application,
        credentials=credentials,
        idempotency_key=f"ci-smoke-{uuid4()}",
    )
    if result.get("status") != "approved" or result.get("decision", {}).get("status") != "approved":
        raise RuntimeError("Low-risk smoke scenario did not receive automatic approval.")
    print("Low-risk scenario: approved")


if __name__ == "__main__":
    run_smoke_test()
