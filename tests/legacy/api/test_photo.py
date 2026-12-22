import hmac
from io import BytesIO
from struct import pack
from tempfile import SpooledTemporaryFile
import time
from urllib.parse import urlencode
from zlib import crc32

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError
from starlette import formparsers

from foodqa.api.photo import MAX_MULTIPART_BYTES, PHOTO_URL, PhotoScanResponse
from foodqa.main import create_app


RESULT = {"text": "Состав: мука, вода", "confidence": 0.6}


def photo_bytes(format, size=(5, 5)):
    buffer = BytesIO()
    Image.new("RGB", size, "white").save(buffer, format)
    return buffer.getvalue()


def padded_png(size):
    payload = photo_bytes("PNG")
    chunk_type = b"faQa"
    data = bytes(size - len(payload) - 12)
    chunk = pack(">I", len(data)) + chunk_type + data + pack(">I", crc32(data, crc32(chunk_type)))
    return payload[:-12] + chunk + payload[-12:]


@pytest.fixture
def spools(monkeypatch):
    opened = []

    def track_spool(*args, **kwargs):
        file = SpooledTemporaryFile(*args, **kwargs)
        opened.append(file)
        return file

    monkeypatch.setattr(formparsers, "SpooledTemporaryFile", track_spool)
    return opened


def send_photo(client, data, name="photo.jpg", content_type="image/jpeg"):
    return client.post(PHOTO_URL, files={"photo": (name, data, content_type)})


@pytest.mark.parametrize("format", ["JPEG", "PNG"])
def test_upload_validates_bytes_passes_a_rewound_stream_and_cleans_up(format, spools):
    data = photo_bytes(format)

    def process(source, actual_format):
        assert not source.closed
        assert actual_format == format
        assert source.tell() == 0
        assert source.read() == data
        return PhotoScanResponse(**RESULT)

    # PNG with a JPEG extension and declared MIME still reaches the processor as PNG.
    response = send_photo(TestClient(create_app(photo_processor=process)), data)
    assert response.status_code == 200
    assert response.json() == RESULT
    assert response.headers["cache-control"] == "no-store"
    assert len(spools) == 1 and spools[0].closed


@pytest.mark.parametrize("size,expected_status", [(10_000_000, 200), (10_000_001, 413)])
def test_file_size_boundary_independent_of_multipart_overhead(size, expected_status, spools):
    received = []

    def process(source, format):
        received.append(len(source.read()))
        return PhotoScanResponse(**RESULT)

    response = send_photo(TestClient(create_app(photo_processor=process)), padded_png(size))
    assert response.status_code == expected_status
    if expected_status == 200:
        assert received == [size]
        assert response.json() == RESULT
    else:
        assert not received
        assert response.json()["error"]["code"] == "PHOTO_TOO_LARGE"
    assert len(spools) == 1 and spools[0].closed


@pytest.mark.parametrize("kind,expected_status,expected_code", [
    ("disguised gif", 415, "UNSUPPORTED_PHOTO_FORMAT"),
    ("truncated jpeg", 422, "INVALID_PHOTO"),
    ("truncated png", 422, "INVALID_PHOTO"),
    ("empty", 422, "INVALID_PHOTO"),
    ("too many pixels", 422, "INVALID_PHOTO"),
])
def test_invalid_images_never_reach_processor(kind, expected_status, expected_code, spools):
    match kind:
        case "disguised gif":
            data = photo_bytes("GIF")
        case "truncated jpeg":
            data = photo_bytes("JPEG")[:-2]
        case "truncated png":
            data = photo_bytes("PNG")[:-1]
        case "empty":
            data = b""
        case "too many pixels":
            payload = photo_bytes("PNG")
            ihdr = b"IHDR" + pack(">II", 8001, 8000) + payload[24:29]
            data = payload[:12] + ihdr + pack(">I", crc32(ihdr)) + payload[33:]

    def unreachable(*args):
        pytest.fail("invalid file reached the processor")

    response = send_photo(TestClient(create_app(photo_processor=unreachable)), data)
    assert response.status_code == expected_status
    assert response.json()["error"]["code"] == expected_code
    assert len(spools) == 1 and spools[0].closed


@pytest.mark.parametrize("mode", ["handler fails", "no handler", "handler returns invalid data"])
def test_processing_error_returns_503_and_closes_spool(mode, spools):
    def fail(source, format):
        assert not source.closed
        assert source.read(2) == b"\xff\xd8"
        if mode == "handler fails":
            raise RuntimeError("private processor detail")
        return PhotoScanResponse.model_construct(text=" ", confidence=0.6)

    app = create_app(photo_processor=None if mode == "no handler" else fail)
    response = send_photo(TestClient(app), photo_bytes("JPEG"))
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "PHOTO_PROCESSING_UNAVAILABLE"
    assert "private processor detail" not in response.text
    assert len(spools) == 1 and spools[0].closed


def test_exactly_one_photo_field_is_required(spools):
    client = TestClient(create_app())
    photo = ("photo.jpg", photo_bytes("JPEG"), "image/jpeg")
    responses = [
        client.post(PHOTO_URL, data={"photo": "text"}),
        client.post(PHOTO_URL, files={"other": photo}),
        client.post(PHOTO_URL, files=[("photo", photo), ("photo", photo)]),
        client.post(PHOTO_URL, data={"extra": "text"}, files={"photo": photo}),
        client.post(PHOTO_URL, headers={"content-type": "multipart/form-data"}),
    ]
    for response in responses:
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "INVALID_PHOTO_UPLOAD"
    assert spools and all(source.closed for source in spools)


def test_incomplete_multipart_closes_an_unfinished_upload(spools):
    client = TestClient(create_app())
    part = b"--q\r\nContent-Disposition: form-data; name=photo; filename=p.png\r\n\r\n"
    response = client.post(
        PHOTO_URL, content=part + padded_png(2_000_000),
        headers={"content-type": "multipart/form-data; boundary=q"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_PHOTO_UPLOAD"
    assert len(spools) == 1 and spools[0].closed


def test_bounds_entire_body_without_trusting_content_length():
    client = TestClient(create_app())
    response = client.post(
        PHOTO_URL,
        content=bytes(MAX_MULTIPART_BYTES + 1),
        headers={"content-type": "multipart/form-data; boundary=q", "content-length": "1"},
    )
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "PHOTO_TOO_LARGE"


def test_telegram_authenticates_each_upload_before_parsing(spools):
    token = "synthetic-key-for-photo-tests"
    app = create_app(
        "postgresql:///unused", auth_mode="telegram", bot_token=token,
        photo_processor=lambda source, fmt: PhotoScanResponse(**RESULT),
    )
    client = TestClient(app)
    issued = int(time.time())
    user = '{"id":42}'
    message = f"auth_date={issued}\nuser={user}".encode()
    secret = hmac.digest(b"WebAppData", token.encode(), "sha256")
    signature = hmac.digest(secret, message, "sha256").hex()
    signed_data = urlencode(dict(auth_date=issued, user=user, hash=signature))
    files = {"photo": ("photo.png", photo_bytes("PNG"), "image/png")}
    for headers in ({}, {"X-Telegram-Init-Data": signed_data.replace("42", "43")}):
        response = client.post(PHOTO_URL, headers=headers, files=files)
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "INVALID_INIT_DATA"
    assert not spools

    response = client.post(PHOTO_URL, headers={"X-Telegram-Init-Data": signed_data}, files=files)
    assert response.status_code == 200
    assert response.json() == RESULT
    assert len(spools) == 1 and spools[0].closed


@pytest.mark.parametrize("confidence", [float("nan"), float("inf"), True, "0.6", -0.01, 1.01])
def test_confidence_must_be_a_finite_number_in_the_closed_interval(confidence):
    with pytest.raises(ValidationError):
        PhotoScanResponse(text="состав", confidence=confidence)


def test_zero_confidence_can_represent_absence_of_text():
    assert PhotoScanResponse(text="", confidence=0).model_dump() == {"text": "", "confidence": 0}
