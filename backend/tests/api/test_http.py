import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from foodqa.api.text import create_api

FIXTURE = Path(__file__).resolve().parents[3] / "docs/fixtures/text-assessment.json"
EXAMPLE = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"][0]
URL = "/api/v1/scans/text"


def test_rejects_overlength_input_before_assessment():
    def unexpected(text, owner):
        pytest.fail("overlength text reached the service")

    response = TestClient(create_api(unexpected)).post(URL, json={"text": "а" * 5001})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_TEXT"


def test_delegates_to_assessment_service():
    inputs = []

    def assess(text, owner):
        assert owner is None
        inputs.append(text)
        return EXAMPLE["response"]

    response = TestClient(create_api(assess)).post(URL, json=EXAMPLE["request"])
    assert inputs == [EXAMPLE["request"]["text"]]
    assert response.status_code == 200
    assert response.json() == EXAMPLE["response"]


@pytest.mark.parametrize("body", [
    b"{}", b'{"text":null}', b'{"text":7}', b'{"text":true}', b"[]",
    b"not-json", b'{"text":"\xff"}', b"",
])
def test_rejects_invalid_request_before_assessment(body):
    def unexpected(text, owner):
        pytest.fail("invalid HTTP input reached the service")

    response = TestClient(create_api(unexpected)).post(
        URL, content=body, headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 422
    assert response.json() == {"error": {
        "code": "INVALID_TEXT", "message": "Введите состав продукта повторно."
    }}
