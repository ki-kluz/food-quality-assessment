import hashlib
import hmac
import time
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient

from foodqa.main import app_from_environment, create_app

URL = "/api/v1/scans/text"
TOKEN = "synthetic-key-for-tests"
HEADER = "X-Telegram-Init-Data"


def signed_data(issued: int) -> str:
    user = '{"id":42,"first_name":"Тест +"}'
    message = f'auth_date={issued}\nquery_id=demo\nuser={user}'.encode()
    key = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
    checksum = hmac.new(key, message, hashlib.sha256).hexdigest()
    return urlencode(dict(user=user, query_id="demo", hash=checksum, auth_date=issued))


def test_protected_route_rechecks_each_request():
    client = TestClient(create_app(auth_mode="telegram", bot_token=TOKEN))
    data = signed_data(int(time.time()))
    body = {"text": "эталон а, эталон б"}
    response = client.post(URL, json=body, headers={HEADER: data})
    assert response.status_code == 200
    assert response.json()["score"] == 87
    for raw in (None, data.replace("query_id=demo", "query_id=other"),
                signed_data(int(time.time()) - 3700), signed_data(int(time.time()) + 300),
                data + "&query_id=demo"):
        response = client.post(URL, json=body, headers={HEADER: raw} if raw else {})
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "INVALID_INIT_DATA"
    assert client.post(URL, content=b"invalid").status_code == 401


@pytest.mark.parametrize("mode,token", [("telegram", None), ("telegram", " "), ("typo", None), ("local", TOKEN)])
def test_protected_configuration_is_fail_closed(mode, token):
    with pytest.raises(ValueError):
        create_app(auth_mode=mode, bot_token=token)


def test_startup_with_token_defaults_to_protected_mode(monkeypatch):
    monkeypatch.delenv("FOODQA_AUTH_MODE", raising=False)
    monkeypatch.delenv("FOODQA_DATABASE_URL", raising=False)
    monkeypatch.setenv("FOODQA_BOT_TOKEN", TOKEN)
    client = TestClient(app_from_environment())
    assert client.post(URL, json={"text": "эталон а"}).status_code == 401
    monkeypatch.setenv("FOODQA_BOT_TOKEN", "")
    with pytest.raises(ValueError):
        app_from_environment()
    monkeypatch.delenv("FOODQA_BOT_TOKEN")
    client = TestClient(app_from_environment())
    assert client.post(URL, json={"text": "эталон а"}).status_code == 200
