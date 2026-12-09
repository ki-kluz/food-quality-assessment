import hmac
import re
import time
from urllib.parse import parse_qsl

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


MAX_AGE_SECONDS = 3600


def valid_init_data(raw: str, secret: bytes, now: int) -> bool:
    try:
        pairs = parse_qsl(raw, keep_blank_values=True, strict_parsing=True,
                          errors="strict", max_num_fields=64)
        fields = dict(pairs)
        if len(fields) != len(pairs):
            return False
        # LF is the Telegram data-check-string field separator.
        if any(not key.isidentifier() or "\n" in value for key, value in pairs):
            return False
        digest = fields.pop("hash")
        timestamp = int(fields["auth_date"])
    except (KeyError, ValueError):
        return False
    if not re.fullmatch("[0-9a-f]{64}", digest) or not 0 <= now - timestamp <= MAX_AGE_SECONDS:
        return False
    signed = "\n".join(f"{key}={fields[key]}" for key in sorted(fields))
    expected = hmac.digest(secret, signed.encode(), "sha256").hex()
    return hmac.compare_digest(digest, expected)


def protect_api(app: FastAPI, bot_token: str) -> None:
    secret = hmac.digest(b"WebAppData", bot_token.encode(), "sha256")

    @app.middleware("http")
    async def authenticate(request: Request, call_next):
        if request.url.path.startswith("/api/"):
            headers = request.headers.getlist("x-telegram-init-data")
            if len(headers) != 1 or not valid_init_data(headers[0], secret, int(time.time())):
                return JSONResponse(status_code=401, content={"error": {
                    "code": "INVALID_INIT_DATA",
                    "message": "Откройте приложение заново из Telegram.",
                }})
        return await call_next(request)
