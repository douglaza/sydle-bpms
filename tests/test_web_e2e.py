from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from playwright.sync_api import Browser, expect

ROOT = Path(__file__).resolve().parents[1]


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_server(process: subprocess.Popen, url: str, log_path: Path) -> None:
    import urllib.error
    import urllib.request

    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"Demo server exited early. Log: {log_path.read_text()}")
        try:
            with urllib.request.urlopen(url, timeout=1):
                return
        except (OSError, urllib.error.URLError):
            time.sleep(0.2)
    raise TimeoutError(f"Demo server did not start. Log: {log_path.read_text()}")


@pytest.fixture(scope="session")
def live_demo_url(tmp_path_factory):
    temp_dir = tmp_path_factory.mktemp("web-e2e")
    sydle_port = _free_port()
    web_port = _free_port()
    sydle_url = f"http://127.0.0.1:{sydle_port}"
    web_url = f"http://127.0.0.1:{web_port}"
    base_env = os.environ.copy()
    base_env.update(
        {
            "MOCK_SYDLE_DATABASE_PATH": str(temp_dir / "mock.sqlite3"),
            "MOCK_SYDLE_CLIENT_ID": "e2e-client",
            "MOCK_SYDLE_CLIENT_SECRET": "e2e-secret",
            "MOCK_SYDLE_TOKEN_TTL_SECONDS": "3600",
            "MOCK_SYDLE_FAILURE_LATENCY_SECONDS": "0",
            "SYDLE_BASE_URL": sydle_url,
            "MOCK_SERVICES_BASE_URL": sydle_url,
            "MOCK_SYDLE_ADMIN_SECRET": "e2e-secret",
            "DEMO_APPLICANT_USERNAME": "applicant",
            "DEMO_APPLICANT_PASSWORD": "applicant-demo",
            "DEMO_ANALYST_USERNAME": "analyst",
            "DEMO_ANALYST_PASSWORD": "analyst-demo",
        }
    )
    processes = []
    log_handles = []
    for module, port, name in [
        ("mock_sydle.main:app", sydle_port, "mock-sydle"),
        ("app.api.main:app", web_port, "web"),
    ]:
        log_path = temp_dir / f"{name}.log"
        log_handle = log_path.open("w", encoding="utf-8")
        log_handles.append(log_handle)
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                module,
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            cwd=ROOT,
            env=base_env,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
        )
        processes.append(process)
        health_url = f"{sydle_url}/health" if name == "mock-sydle" else f"{web_url}/health"
        _wait_for_server(process, health_url, log_path)

    try:
        yield web_url
    finally:
        for process in reversed(processes):
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        for handle in log_handles:
            handle.close()


@pytest.mark.parametrize(
    ("scenario", "expected_status", "expected_decision"),
    [
        ("1. Low-risk customer", "approved", "approved"),
        ("2. Similar name: manual review", "in_review", "manual_review"),
        ("3. High-risk country and foreign income", "in_review", "manual_review"),
        ("4. Temporary Sydle error and retry", "approved", "approved"),
    ],
)
def test_demo_scenario_in_browser(
    browser: Browser,
    live_demo_url: str,
    scenario: str,
    expected_status: str,
    expected_decision: str,
):
    if scenario.startswith("4."):
        analyst_context = browser.new_context(
            http_credentials={"username": "analyst", "password": "analyst-demo"}
        )
        analyst_page = analyst_context.new_page()
        analyst_page.goto(f"{live_demo_url}/compliance")
        # Espera o GET inicial terminar (senão ele sobrescreve o select)
        expect(analyst_page.locator("#failure-mode-state")).to_contain_text(
            "Current mode:",
            timeout=10_000,
        )
        analyst_page.locator("#failure-mode").select_option("http_500_once")
        with analyst_page.expect_response(
            lambda r: r.url.endswith("/demo/mock/failure-mode") and r.request.method == "PUT"
        ) as response_info:
            analyst_page.get_by_role("button", name="Apply mock setting").click()
        response = response_info.value
        assert response.ok, response.text()
        body = response.json()
        assert body.get("failure_mode") == "http_500_once", body
        assert body.get("one_time_failures_remaining") == 1, body
        expect(analyst_page.locator("#failure-mode-state")).to_contain_text(
            "One HTTP 500 is queued",
            timeout=10_000,
        )
        analyst_context.close()

    context = browser.new_context(
        http_credentials={"username": "applicant", "password": "applicant-demo"}
    )
    page = context.new_page()
    page.goto(live_demo_url)
    expect(page.get_by_text("DEMONSTRATION ONLY")).to_be_visible()
    page.get_by_role("button", name=scenario, exact=True).click()
    full_tax_id = page.locator('input[name="tax_id"]').input_value()
    page.get_by_role("button", name="Submit application").click()
    expect(page.locator("#submission-result")).to_contain_text(expected_status.replace("_", " "))
    expect(page.locator("#submission-result")).to_contain_text(expected_decision.replace("_", " "))

    detail_link = page.get_by_role("link", name="Open process details")
    process_url = detail_link.get_attribute("href")
    page.get_by_role("button", name="Replay with the same idempotency key").click()
    expect(page.locator("#submission-result")).to_contain_text("Idempotent replay")
    assert detail_link.get_attribute("href") == process_url

    detail_link.click()
    expect(page.get_by_role("heading", name="Risk assessment")).to_be_visible()
    expect(page.get_by_role("heading", name="Process timeline")).to_be_visible()
    expect(page.get_by_role("heading", name="Audit history")).to_be_visible()
    expect(page.get_by_text("Tax ID", exact=True)).to_be_visible()
    for factor in ["Country", "Pep", "Sanctions", "Income", "Occupation"]:
        expect(page.locator(".factor-list")).to_contain_text(factor)
    assert full_tax_id not in page.locator("body").inner_text()
    context.close()

    if scenario.startswith("2."):
        analyst_context = browser.new_context(
            http_credentials={"username": "analyst", "password": "analyst-demo"}
        )
        analyst_page = analyst_context.new_page()
        analyst_page.goto(f"{live_demo_url}/compliance")
        expect(analyst_page.locator(".select-task")).to_have_count(1)
        analyst_page.get_by_role("button", name="Review").click()
        analyst_page.locator('select[name="decision"]').select_option("approved")
        analyst_page.locator('textarea[name="reason"]').fill("Name screened; documents verified")
        analyst_page.get_by_role("button", name="Record decision").click()
        expect(analyst_page.locator("#decision-result")).to_contain_text(
            "Decision recorded: approved"
        )
        analyst_context.close()


def test_analyst_profile_can_open_queue_but_applicant_cannot(
    browser: Browser,
    live_demo_url: str,
):
    analyst = browser.new_context(
        http_credentials={"username": "analyst", "password": "analyst-demo"}
    )
    analyst_page = analyst.new_page()
    analyst_page.goto(f"{live_demo_url}/compliance")
    expect(analyst_page.get_by_role("heading", name="Compliance review queue")).to_be_visible()
    expect(analyst_page.get_by_role("heading", name="Mock Sydle controls")).to_be_visible()
    analyst.close()

    applicant = browser.new_context(
        http_credentials={"username": "applicant", "password": "applicant-demo"}
    )
    applicant_page = applicant.new_page()
    response = applicant_page.goto(f"{live_demo_url}/compliance")
    assert response is not None and response.status == 403
    expect(applicant_page.get_by_role("heading", name="403")).to_be_visible()
    applicant.close()
