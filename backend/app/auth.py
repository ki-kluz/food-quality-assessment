import hmac, hashlib, json, time
from urllib.parse import parse_qsl
from fastapi import Header, HTTPException
from .config import BOT_TOKEN, DEV_MODE, ADMIN_IDS

def verify_init_data(init_data: str) -> int:
    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    got = pairs.pop("hash", None)
    if not got:
        raise ValueError("no hash")
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calc, got):
        raise ValueError("bad signature")
    if time.time() - int(pairs.get("auth_date", "0")) > 86400:
        raise ValueError("expired")
    return int(json.loads(pairs["user"])["id"])

async def current_user(x_telegram_init_data: str = Header(""), x_dev_user: str | None = Header(None)) -> int:
    if DEV_MODE and x_dev_user:
        return int(x_dev_user)
    try:
        return verify_init_data(x_telegram_init_data)
    except Exception:
        raise HTTPException(401, "Откройте приложение через Telegram")

async def admin_user(x_telegram_init_data: str = Header(""), x_dev_user: str | None = Header(None)) -> int:
    uid = await current_user(x_telegram_init_data, x_dev_user)
    if uid not in ADMIN_IDS:
        raise HTTPException(403, "Нет доступа")
    return uid
