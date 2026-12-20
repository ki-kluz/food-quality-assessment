"""Общие входы и запросы к тестируемому API."""

import itertools

import pytest

srs = pytest.mark.srs
API = "/api/v1/"
TEXT = API + "scans/text"
PHOTO = API + "scans/image"
PREVIEW = API + "scans/preview"
HISTORY = API + "history"
IMPORT = API + "admin/ingredients"
WEIGHT = API + "admin/categories/"
M = "молоко, сахар, соль"
X = "абракадабра"
A, B = "эталон а", "эталон б"
users = itertools.count(10001)


def user(n):
    return {"X-Dev-User": str(n)}


def scan(client, uid, text=M):
    r = client.post(TEXT, json={"text": text}, headers=user(uid))
    assert r.status_code == 200, r.text
    return r.json()


def history(client, uid, **params):
    r = client.get(HISTORY, headers=user(uid), params=params)
    assert r.status_code == 200
    return r.json()["items"]


def entry(name, penalty, **kw):
    return dict(name=name, category=name, penalty=penalty, is_additive=False, **kw)


def upload(client, uid, data, name="label.png"):
    return client.post(PHOTO, headers=user(uid), files={"image": (name, data, "image/png")})
