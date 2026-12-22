"""Управляемые ответы провайдера. Никаких сетевых запросов к LLM."""

import httpx
import pytest
from app import llm
from support import API, HISTORY, scan, srs, user


@srs("FR-073", "NFR-011", "BR-002")
@pytest.mark.parametrize(
    "text",
    ["а" * 999, "а" * 1000, "Оценка 94 из 100"],
    ids=["999", "1000", "correct"],
)
def test_explanation_contract(client, uid, monkeypatch, text):
    async def model(_):
        return text

    monkeypatch.setattr(llm, "explain", model)
    original = scan(client, uid)
    path = str(original["id"])
    response = client.post(API + "scans/" + path + "/explain", headers=user(uid))
    after = client.get(HISTORY + "/" + path, headers=user(uid)).json()
    assert after["score"] == original["score"] and after["negatives"] == original["negatives"]
    assert response.status_code == 200 and after["explanation"] == text


@srs("FR-075", "NFR-023", "BR-002")
@pytest.mark.parametrize("mode", ["timeout", "empty", "no-key", "http-error", "invalid-response"])
def test_provider_failure(client, uid, monkeypatch, mode):
    async def reply(*args, **kwargs):
        if mode == "timeout":
            raise httpx.ReadTimeout("test")
        if mode == "http-error":
            return httpx.Response(503)
        if mode == "invalid-response":
            return httpx.Response(200, json={})
        return httpx.Response(200, json={"choices": [{"message": {"content": "  "}}]})

    monkeypatch.setattr(llm, "LLM_API_KEY", "" if mode == "no-key" else "fake")
    monkeypatch.setattr(llm.httpx.AsyncClient, "post", reply)
    original = scan(client, uid)
    path = str(original["id"])
    r = client.post(API + "scans/" + path + "/explain", headers=user(uid))
    assert r.status_code == 503 and "недоступно" in r.json()["detail"]
    assert client.get(HISTORY + "/" + path, headers=user(uid)).json() == original
