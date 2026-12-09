import hmac
import json
import re
import time
from urllib.parse import parse_qsl

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


MAX_AGE_SECONDS = 3600


class InvalidInitData(Exception):
    """Telegram launch data is missing or invalid."""


def invalid_init_data(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=401, content={"error": {
        "code": "INVALID_INIT_DATA",
        "message": "Откройте приложение заново из Telegram.",
    }})


def telegram_user_id(raw: str, secret: bytes, now: int) -> int | None:
    try:
        pairs = parse_qsl(raw, keep_blank_values=True, strict_parsing=True,
                          errors="strict", max_num_fields=64)
        fields = dict(pairs)
        if len(fields) != len(pairs):
            return None
        # LF is the Telegram data-check-string field separator.
        if any(not key.isidentifier() or "\n" in value for key, value in pairs):
            return None
        digest = fields.pop("hash")
        timestamp = int(fields["auth_date"])
    except (KeyError, ValueError):
        return None
    if not re.fullmatch("[0-9a-f]{64}", digest) or not 0 <= now - timestamp <= MAX_AGE_SECONDS:
        return None
    signed = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    expected = hmac.digest(secret, signed.encode(), "sha256").hex()
    if not hmac.compare_digest(digest, expected):
        return None

    try:
        user = json.loads(fields["user"])
    except (KeyError, ValueError, RecursionError):
        return None
    user_id = user.get("id") if isinstance(user, dict) else None
    if type(user_id) is int and 0 < user_id < 2**52:
        return user_id
    return None


def protect_api(app: FastAPI, bot_token: str) -> None:
    secret = hmac.digest(b"WebAppData", bot_token.encode(), "sha256")

    @app.middleware("http")
    async def authenticate(request: Request, call_next):
        if request.url.path.startswith("/api/"):
            headers = request.headers.getlist("x-telegram-init-data")
            owner = telegram_user_id(headers[0], secret, int(time.time())) if len(headers) == 1 else None
            if owner is None:
                return invalid_init_data(request, InvalidInitData())
            request.state.telegram_user_id = owner
        return await call_next(request)
