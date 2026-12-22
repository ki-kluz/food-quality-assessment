import pytest
from support import PREVIEW, TEXT, M, X, history, scan, srs, user


@srs("FR-028", "FR-029")
@pytest.mark.parametrize("value", [None, 123, False, [], {"name": "молоко"}])
def test_wrong_type(client, uid, value):
    response = client.post(TEXT, json={"text": value}, headers=user(uid))
    assert (response.status_code, len(history(client, uid))) == (422, 0)


@srs("FR-028", "FR-029")
@pytest.mark.parametrize("data", [b"{", b"{}", b"[]", b"null", b""])
def test_invalid_body(client, uid, data):
    r = client.post(TEXT, headers={**user(uid), "Content-Type": "application/json"}, content=data)
    assert r.status_code == 422
    assert history(client, uid) == []


@srs("FR-045", "FR-046", "FR-047")
@pytest.mark.parametrize(
    "value", ["", " ", "\t\n", " , , ", "я", "яя", "ЯК.", "Состав: Як. ГОСТ 1", "Состав: "]
)
def test_retry(client, uid, value):
    r = client.post(TEXT, json={"text": value}, headers=user(uid))
    assert r.status_code == 422
    assert "ещё раз" in r.json()["detail"].lower()
    assert not history(client, uid)
    assert scan(client, uid, "сыр")["ingredients"] == ["сыр"]


@srs("FR-028", "FR-029")
@pytest.mark.parametrize("n", [4999, 5000, 5001])
def test_raw_length(client, uid, n):
    r = client.post(TEXT, json={"text": "сахар".ljust(n)}, headers=user(uid))
    assert r.status_code == (200 if n <= 5000 else 422)
    assert len(history(client, uid)) == int(n <= 5000)


@srs("FR-049", "FR-052")
@pytest.mark.parametrize("raw", ["сахарр", "молокоо", "САХАР", "соль", "Е-211", "молоко"])
def test_recognition(client, uid, raw):
    r = scan(client, uid, raw)
    assert r["rated"] and not r["unknown"]
    assert len(r["ingredients"]) == 1


@srs("FR-057")
@pytest.mark.parametrize("raw", [X, "неизвестный компонент"])
def test_no_match(client, uid, raw):
    r = client.post(TEXT, json={"text": raw}, headers=user(uid))
    assert r.status_code == 200
    result = r.json()
    assert result["rated"] is False and result["id"] is None
    assert result["unknownShare"] == 1 and result["unknown"] == [raw]
    assert result["full"] == raw
    assert history(client, uid) == []


@srs("FR-054", "FR-061", "NFR-012")
@pytest.mark.parametrize("n", [1, 3, 4, 5])
def test_unknown_occurrences(client, uid, n):
    r = scan(client, uid, ", ".join(["молоко"] * (10 - n) + [X] * n))
    assert r["id"] is not None and len(history(client, uid)) == 1
    assert r["unknown"] == [X] * n
    assert r["unknownShare"] == pytest.approx(n / 10)
    assert r["negatives"] == []


@srs("FR-076")
@pytest.mark.parametrize(
    "text,flagged", [(M, ["сахар", "соль"]), ("молоко", []), ("соль", ["соль"]), ("", [])]
)
def test_preview(client, uid, text, flagged):
    r = client.post(PREVIEW, headers=user(uid), json={"text": text})
    assert r.status_code == 200 and r.json()["flagged"] == flagged
    assert not history(client, uid)


@srs("FR-036", "FR-044")
@pytest.mark.parametrize(
    "text", ["смесь (соль, сахар), вода", "вода, смесь (соль, сахар (молоко, какао)), вода"]
)
def test_preserve_structure(client, uid, text):
    r = scan(client, uid, text)
    assert r["full"] == text
    assert history(client, uid)[0]["list"] == text


@srs("FR-028")
@pytest.mark.parametrize("value", [None, True, 123, ["молоко"], {"name": "соль"}])
def test_preview_requires_string(client, uid, value):
    assert client.post(PREVIEW, headers=user(uid), json={"text": value}).status_code == 422
    assert not history(client, uid)
