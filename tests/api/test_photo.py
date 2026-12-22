import pytest
from app import ocr
from support import PHOTO, M, history, srs, upload, user


@srs("FR-007", "FR-009")
@pytest.mark.parametrize(
    "data", [b"", b"GIF89a", b"BM", b"RIFF", b"not an image", b"\xff\xd8", b"\x89PNG"]
)
def test_invalid_image(client, uid, data, monkeypatch):
    def forbidden(*args):
        pytest.fail("Недопустимый файл передан OCR")

    monkeypatch.setattr(ocr, "run_ocr_multi", forbidden)
    assert upload(client, uid, data).status_code == 415
    assert not history(client, uid)


@srs("FR-005", "FR-007", "FR-009")
@pytest.mark.parametrize("name", ["photo", "images", "file"])
def test_required_image(client, uid, name, label):
    assert client.post(PHOTO, headers=user(uid), files={name: ("f", label)}).status_code == 422


@srs("FR-008", "FR-010", "NFR-006")
@pytest.mark.parametrize("size", [9_999_999, 10_000_000, 10_000_001, 10_485_759, 10_485_760, 10_485_761])
def test_decimal_mb(client, uid, label, size, monkeypatch):
    """Граница по протоколу ФТ-03. 10 МБ равны 10 000 000 байт."""
    seen = []

    def read(data):
        seen.append(len(data))
        return [M], 0.8

    monkeypatch.setattr(ocr, "run_ocr_multi", read)
    r = upload(client, uid, label.ljust(size, b"\0"))
    expected = (200, [size]) if size <= 10_000_000 else (413, [])
    assert (r.status_code, seen) == expected


@srs("FR-012", "FR-021", "FR-027")
@pytest.mark.parametrize("conf", [0, 0.01, 0.59, 0.60, 0.99, 1])
def test_ocr_response(client, uid, label, conf, monkeypatch):
    monkeypatch.setattr(ocr, "run_ocr_multi", lambda data: ([M], conf))
    r = upload(client, uid, label)
    assert not history(client, uid)
    if conf == 0:
        assert r.status_code == 422 and "введите" in r.json()["detail"].lower()
    else:
        assert r.status_code == 200
        assert r.json()["confidence"] == conf and r.json()["text"].lower() == M


def test_explicit_gluten_and_trace_note(client, uid, label, monkeypatch):
    raw = "Состав: вода, глютен, соль. Может содержать следы орехов. Пищевая ценность 100 г"
    monkeypatch.setattr(ocr, "run_ocr_multi", lambda data: ([raw], 0.9))
    result = upload(client, uid, label).json()
    assert result["text"].lower() == "вода, глютен, соль"
    assert result["label_note"] == "Может содержать следы орехов."


@srs("FR-026", "UI-054", "UI-055")
def test_ocr_error(client, uid, label, monkeypatch):
    def fail(data):
        raise RuntimeError("internal detail")

    monkeypatch.setattr(ocr, "run_ocr_multi", fail)
    r = upload(client, uid, label)
    assert r.status_code == 422 and "internal detail" not in r.text
    detail = r.json()["detail"].lower()
    assert "введ" in detail and ("вручную" in detail or "текст" in detail)
    assert not history(client, uid)
