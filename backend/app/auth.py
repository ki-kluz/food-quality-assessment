import hmac, hashlib, json, time
from urllib.parse import parse_qsl
from fastapi import Header, HTTPException, Request, Depends
from .config import BOT_TOKEN, DEV_MODE, ADMIN_IDS

def verify_init_data(init_data: str) -> int:
    if not BOT_TOKEN:
        raise ValueError("Telegram не настроен")
    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    got = pairs.pop("hash", None)
    if not got:
        raise ValueError("no hash")
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calc, got):
        raise ValueError("bad signature")
    if not -60 <= time.time() - int(pairs.get("auth_date", "0")) <= 86400:
        raise ValueError("expired")
    return int(json.loads(pairs["user"])["id"])

async def current_user(request: Request, x_telegram_init_data: str = Header(""), x_dev_user: str | None = Header(None)) -> int:
    try:
        uid = int(x_dev_user) if DEV_MODE and x_dev_user else verify_init_data(x_telegram_init_data)
        if not 0 < uid < 2**63:
            raise ValueError
    except Exception:
        raise HTTPException(401, "Откройте приложение через Telegram")
    pool = request.app.state.pool
    blocked = await pool.fetchval("""
        SELECT b.telegram_id IS NOT NULL FROM users u LEFT JOIN blocked_users b USING(telegram_id)
        WHERE u.telegram_id=$1""", uid)
    if blocked is None:
        await pool.execute("INSERT INTO users(telegram_id) VALUES($1) ON CONFLICT DO NOTHING", uid)
    elif blocked and uid not in ADMIN_IDS:
        raise HTTPException(403, "Доступ заблокирован администратором")
    return uid

async def admin_user(uid: int = Depends(current_user)) -> int:
    if uid not in ADMIN_IDS:
        raise HTTPException(403, "Нет доступа")
    return uid
