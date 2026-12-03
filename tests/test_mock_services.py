import pytest
from fastapi.testclient import TestClient

from mock_services import fx
from mock_services.config import MockServicesSettings
from mock_services.main import create_app as create_mock_services_app
from mock_sydle.config import MockSettings
from mock_sydle.main import create_app


@pytest.fixture
def client(tmp_path):
    settings = MockSettings(
        database_path=tmp_path / "mock.sqlite3",
        client_id="test-client",
        client_secret="test-secret",
        token_ttl_seconds=3600,
        failure_latency_seconds=0,
    )
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def test_screening_finds_exact_sanctions_entry(client):
    response = client.post(
        "/screening",
        json={"full_name": "Alexandra Example Doe"},
    )

    assert response.status_code == 200
    result = response.json()
    assert result["matched"] is True
    assert result["matches"][0]["match_id"] == "MOCK-SAN-001"
    assert result["matches"][0]["category"] == "sanctions"
    assert result["matches"][0]["score"] == 100


def test_standalone_mock_services_app_exposes_health_and_screening():
    app = create_mock_services_app(MockServicesSettings())
    with TestClient(app) as standalone_client:
        assert standalone_client.get("/health").json() == {"status": "ok"}
        response = standalone_client.post(
            "/screening",
            json={"full_name": "Jordan Sample Person"},
        )

    assert response.status_code == 200
    assert response.json()["matches"][0]["category"] == "pep"


def test_screening_finds_approximate_name(client):
    response = client.post(
        "/screening",
        json={"full_name": "Alexandra Exampel Doe"},
    )

    assert response.status_code == 200
    assert response.json()["matched"] is True
    assert response.json()["matches"][0]["category"] == "sanctions"
    assert 80 <= response.json()["matches"][0]["score"] < 100


def test_screening_finds_pep_and_returns_ranked_limited_matches(client):
    response = client.post(
        "/screening",
        json={"full_name": "Jordan Sample Person", "minimum_score": 50, "max_results": 2},
    )

    assert response.status_code == 200
    matches = response.json()["matches"]
    assert len(matches) <= 2
    assert matches[0]["category"] == "pep"
    assert matches[0]["score"] >= matches[-1]["score"]


def test_screening_returns_no_match_and_normalizes_whitespace(client):
    response = client.post(
        "/screening",
        json={"full_name": "  A completely different person  "},
    )

    assert response.status_code == 200
    assert response.json() == {
        "query": "A completely different person",
        "matched": False,
        "matches": [],
    }


@pytest.mark.parametrize(
    "body",
    [
        {"full_name": " "},
        {"full_name": "Ana", "minimum_score": 101},
        {"full_name": "Ana", "max_results": 0},
    ],
)
def test_screening_validates_query_options(client, body):
    assert client.post("/screening", json=body).status_code == 422


def test_fx_conversion_uses_fixed_rates_and_normalizes_currency_codes(client):
    response = client.post(
        "/fx/convert",
        json={
            "amount": 10,
            "from_currency": "usd",
            "to_currency": "brl",
        },
    )

    assert response.status_code == 200
    assert response.json() == {
        "amount": 10,
        "from_currency": "USD",
        "to_currency": "BRL",
        "converted_amount": 52,
        "base_exchange_rate": 5.2,
        "exchange_rate": 5.2,
        "variation_percent": 0,
        "rate_source": "mock_fixed",
    }


def test_fx_conversion_rounds_amount_and_supports_same_currency(client):
    response = client.post(
        "/fx/convert",
        json={
            "amount": "10.129",
            "from_currency": "EUR",
            "to_currency": "EUR",
        },
    )

    assert response.status_code == 200
    assert response.json()["converted_amount"] == 10.13
    assert response.json()["exchange_rate"] == 1


@pytest.mark.parametrize(
    "body",
    [
        {"amount": 0, "from_currency": "USD", "to_currency": "BRL"},
        {"amount": 10, "from_currency": "XXX", "to_currency": "BRL"},
        {"amount": 10, "from_currency": "USD", "to_currency": "XXX"},
    ],
)
def test_fx_rejects_invalid_amount_or_unsupported_currency(client, body):
    response = client.post("/fx/convert", json=body)

    assert response.status_code == 422


def test_fx_applies_configured_variation_when_requested(tmp_path, monkeypatch):
    settings = MockSettings(
        database_path=tmp_path / "variation.sqlite3",
        client_id="test-client",
        client_secret="test-secret",
        token_ttl_seconds=3600,
        failure_latency_seconds=0,
        fx_max_variation_percent=5,
    )

    def fixed_variation(minimum: float, maximum: float) -> float:
        assert minimum == -5
        assert maximum == 5
        return 2.5

    monkeypatch.setattr(fx.random, "uniform", fixed_variation)
    with TestClient(create_app(settings)) as varied_client:
        response = varied_client.post(
            "/fx/convert",
            json={
                "amount": 100,
                "from_currency": "USD",
                "to_currency": "BRL",
            },
        )

    assert response.status_code == 200
    result = response.json()
    assert result["base_exchange_rate"] == 5.2
    assert result["variation_percent"] == 2.5
    assert result["exchange_rate"] == pytest.approx(5.33)
    assert result["converted_amount"] == 533


def test_fx_variation_can_be_disabled_per_request(tmp_path, monkeypatch):
    settings = MockSettings(
        database_path=tmp_path / "no-variation.sqlite3",
        client_id="test-client",
        client_secret="test-secret",
        token_ttl_seconds=3600,
        failure_latency_seconds=0,
        fx_max_variation_percent=5,
    )

    def fail_variation(minimum: float, maximum: float) -> float:
        pytest.fail(f"unexpected variation range: {minimum} to {maximum}")

    monkeypatch.setattr(fx.random, "uniform", fail_variation)
    with TestClient(create_app(settings)) as stable_client:
        response = stable_client.post(
            "/fx/convert",
            json={
                "amount": 100,
                "from_currency": "USD",
                "to_currency": "BRL",
                "apply_variation": False,
            },
        )

    assert response.status_code == 200
    assert response.json()["variation_percent"] == 0
    assert response.json()["converted_amount"] == 520


def test_fx_settings_read_optional_variation_limit(monkeypatch, tmp_path):
    monkeypatch.setenv("MOCK_SYDLE_DATABASE_PATH", str(tmp_path / "mock.sqlite3"))
    monkeypatch.setenv("MOCK_FX_MAX_VARIATION_PERCENT", "3.5")
    settings = MockSettings.from_env()

    assert settings.fx_max_variation_percent == 3.5
