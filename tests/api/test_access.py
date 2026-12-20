"""Только локальные тестовые профили и искусственная подпись собственного стенда."""

import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

import pytest
from app import auth
from support import API, HISTORY, IMPORT, PHOTO, PREVIEW, TEXT, WEIGHT, srs, user


def telegram(uid, age):
    fields = dict(user=json.dumps({"id": uid}), auth_date=str(int(time.time()) - age))
    key = hmac.digest(b"WebAppData", auth.BOT_TOKEN.encode(), hashlib.sha256)
    msg = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    return {
        "X-Telegram-Init-Data": urlencode(
            dict(fields, hash=hmac.digest(key, msg.encode(), "sha256").hex())
        )
    }


@srs("NFR-013")
@pytest.mark.parametrize("mode", ["missing", "modified", "expired", "dev_header"])
def test_revalidate(client, uid, mode, monkeypatch):
    monkeypatch.setattr(auth, "DEV_MODE", False)
    valid = telegram(uid, 0)
    assert client.get(HISTORY, headers=valid).status_code == 200
    invalid = {
        "missing": {},
        "modified": {k: v + "1" for k, v in valid.items()},
        "expired": telegram(uid, 90000),
        "dev_header": user(uid),
    }
    assert client.get(HISTORY, headers=invalid[mode]).status_code == 401


@srs("NFR-013")
@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", HISTORY),
        ("GET", HISTORY + "/1"),
        ("DELETE", HISTORY),
        ("DELETE", HISTORY + "/1"),
        ("POST", TEXT),
        ("POST", PHOTO),
        ("POST", PREVIEW),
        ("POST", API + "scans/1/explain"),
        ("GET", API + "rules"),
        ("POST", IMPORT),
        ("PUT", WEIGHT + "тест"),
    ],
)
def test_sign_in_required(client, method, path):
    assert client.request(method, path).status_code == 401


@srs("BR-004")
@pytest.mark.parametrize(
    "method,path,body", [("POST", IMPORT, []), ("PUT", WEIGHT + "молоко", {"weight": 5})]
)
def test_admin_only(client, uid, method, path, body):
    assert client.request(method, path, json=body, headers=user(uid)).status_code == 403
