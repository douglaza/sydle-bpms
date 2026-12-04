from __future__ import annotations

from copy import deepcopy
from typing import Any

DEMO_SCENARIOS: dict[str, dict[str, Any]] = {
    "low_risk": {
        "label": "1. Low-risk customer",
        "application": {
            "applicant": {
                "full_name": "Elena Costa",
                "date_of_birth": "1987-06-12",
                "nationality": "BR",
                "residence_country": "BR",
                "tax_id": "DEMO-BR-123456",
                "income": 5000,
                "income_currency": "BRL",
                "occupation": "Teacher",
                "is_pep": False,
            },
            "documents": [
                {
                    "document_type": "CPF",
                    "document_number": "DEMO-CPF-12345",
                    "issuing_country": "BR",
                    "issue_date": "2020-01-01",
                    "expiry_date": "2030-12-31",
                }
            ],
        },
    },
    "sanctions_review": {
        "label": "2. Similar name: manual review",
        "application": {
            "applicant": {
                "full_name": "Alexandra E Doe",
                "date_of_birth": "1988-03-20",
                "nationality": "BR",
                "residence_country": "BR",
                "tax_id": "DEMO-BR-234567",
                "income": 5000,
                "income_currency": "BRL",
                "occupation": "Teacher",
                "is_pep": False,
            },
            "documents": [
                {
                    "document_type": "CPF",
                    "document_number": "DEMO-CPF-23456",
                    "issuing_country": "BR",
                    "issue_date": "2020-01-01",
                    "expiry_date": "2030-12-31",
                }
            ],
        },
    },
    "high_risk": {
        "label": "3. High-risk country and foreign income",
        "application": {
            "applicant": {
                "full_name": "Chris Riverstone",
                "date_of_birth": "1985-09-10",
                "nationality": "KP",
                "residence_country": "KP",
                "tax_id": "DEMO-KP-345678",
                "income": 150000,
                "income_currency": "GBP",
                "occupation": "Cryptocurrency exchange operator",
                "is_pep": False,
            },
            "documents": [
                {
                    "document_type": "passport",
                    "document_number": "DEMO-PASSPORT-34567",
                    "issuing_country": "KP",
                    "issue_date": "2020-01-01",
                    "expiry_date": "2030-12-31",
                }
            ],
        },
    },
    "transient_retry": {
        "label": "4. Temporary Sydle error and retry",
        "application": {
            "applicant": {
                "full_name": "Casey Austin",
                "date_of_birth": "1991-04-15",
                "nationality": "BR",
                "residence_country": "BR",
                "tax_id": "DEMO-BR-456789",
                "income": 5000,
                "income_currency": "BRL",
                "occupation": "Engineer",
                "is_pep": False,
            },
            "documents": [
                {
                    "document_type": "CPF",
                    "document_number": "DEMO-CPF-45678",
                    "issuing_country": "BR",
                    "issue_date": "2020-01-01",
                    "expiry_date": "2030-12-31",
                }
            ],
        },
    },
}


def get_demo_scenarios() -> dict[str, dict[str, Any]]:
    return deepcopy(DEMO_SCENARIOS)
