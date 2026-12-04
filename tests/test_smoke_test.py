from __future__ import annotations

import json

import pytest

from scripts import smoke_test


class FakeResponse:
    status = 200

    def __init__(self, value: dict):
        self.content = json.dumps(value).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self) -> bytes:
        return self.content


def test_smoke_test_checks_health_and_automatic_approval(monkeypatch, capsys):
    for name, value in {
        "DEMO_API_URL": "https://demo.example",
        "DEMO_SYDLE_URL": "https://sydle.example",
        "DEMO_SERVICES_URL": "https://services.example",
        "DEMO_APPLICANT_USERNAME": "applicant",
        "DEMO_APPLICANT_PASSWORD": "demo-password",
    }.items():
        monkeypatch.setenv(name, value)

    application = {"applicant": {"full_name": "Synthetic Person"}, "documents": []}
    calls = []

    def fake_urlopen(request, timeout):
        calls.append(request)
        if request.full_url.endswith("/health"):
            return FakeResponse({"status": "ok"})
        if request.full_url.endswith("/demo/scenarios"):
            return FakeResponse({"low_risk": {"application": application}})
        if request.full_url.endswith("/applications"):
            assert request.method == "POST"
            assert request.get_header("Idempotency-key").startswith("ci-smoke-")
            assert json.loads(request.data) == application
            return FakeResponse(
                {
                    "status": "approved",
                    "decision": {"status": "approved"},
                }
            )
        raise AssertionError(f"Unexpected smoke-test URL: {request.full_url}")

    monkeypatch.setattr(smoke_test, "urlopen", fake_urlopen)
    monkeypatch.setattr(smoke_test.time, "sleep", lambda _: None)

    smoke_test.run_smoke_test()

    assert sum(request.full_url.endswith("/health") for request in calls) == 3
    assert "Low-risk scenario: approved" in capsys.readouterr().out


def test_smoke_test_requires_valid_service_urls(monkeypatch):
    monkeypatch.setenv("DEMO_API_URL", "not-a-url")

    with pytest.raises(RuntimeError, match="DEMO_API_URL must be an absolute"):
        smoke_test.run_smoke_test()
