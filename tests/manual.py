"""Два дополнительных эталона для ручной проверки в браузере."""

import asyncio
import os
import sys
from urllib.parse import parse_qs, urlsplit

import asyncpg
import uvicorn
from app.catalog import upsert
from app.config import DATABASE_URL, DEV_MODE
from app.main import app


async def add_examples():
    db = urlsplit(DATABASE_URL)
    socket = parse_qs(db.query).get("host", [""])[0]
    if not (
        DEV_MODE
        and db.path == "/lab_evidence"
        and socket == os.getenv("PGHOST")
        and socket.startswith(("/private/tmp/fqa-", "/tmp/fqa-"))
    ):
        sys.exit("Нужна временная БД. Запустите через run.py manual.")
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        async with conn.transaction():
            for name, penalty, weight in [("эталон а", 10, 80), ("эталон б", 20, 50)]:
                await upsert(conn, dict(name=name, category=name, penalty=penalty))
                await conn.execute(
                    "UPDATE ingredient_category SET weight=$1 WHERE name=$2", weight, name
                )
    finally:
        await conn.close()


if __name__ == "__main__":
    port = int(sys.argv[1])
    asyncio.run(add_examples())
    url = f"http://127.0.0.1:{port}"
    print(f"\nОткройте в браузере после Application startup complete\n{url}/?dev=43")
    print(f"Второй профиль для проверки истории\n{url}/?dev=44")
    print("Старт → Ввести текст → молоко, сахар, соль → Оценка")
    print("Эталоны для РС-11 добавлены. Завершение через Ctrl+C.\n")
    # Для офлайн-показа браузер загружает только локальные ресурсы Mini App.
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=port,
        headers=[
            (
                "Content-Security-Policy",
                "default-src 'self' 'unsafe-inline' data: blob:; frame-ancestors 'none'",
            )
        ],
    )
