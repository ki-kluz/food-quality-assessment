import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from foodqa.main import create_app

FIXTURE = Path(__file__).resolve().parents[3] / "docs/fixtures/text-assessment.json"
CASES = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]
URL = "/api/v1/scans/text"


@pytest.fixture(params=["fixture", "postgres"])
def client(request):
    dsn = None
    if request.param == "postgres":
        dsn = os.environ.get("FOODQA_TEST_DATABASE_URL")
        if not dsn:
            pytest.skip("Set FOODQA_TEST_DATABASE_URL to a migrated and seeded local test database")
    return TestClient(create_app(dsn))


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
def test_api_assessment(client, case):
    response = client.post(URL, json=case["request"])
    assert response.status_code == case["status"]
    assert response.json() == case["response"]


def test_short_cleaned_area(client):
    response = client.post(URL, json={"text": "Состав: я"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_TEXT"
