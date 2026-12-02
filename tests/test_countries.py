from app.domain.countries import load_countries


def test_loads_brazil_country_config():
    countries = load_countries()

    assert countries["BR"].name == "Brazil"
    assert countries["BR"].currency == "BRL"
    assert "CPF" in countries["BR"].accepted_documents
    assert countries["BR"].minimum_age == 18


def test_loads_high_risk_country():
    countries = load_countries()

    assert countries["KP"].country_risk == 5
