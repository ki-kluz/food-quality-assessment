"""Заливает справочник из db/ingredients.js (тот же файл использует демо-режим фронта).
    docker compose exec api python -m app.seed
Повторный запуск безопасен: записи обновляются."""
import asyncio, asyncpg, json, pathlib, re
from .config import DATABASE_URL, SCHEMA_FILE, INGREDIENTS_JS
from .catalog import upsert

SRC = INGREDIENTS_JS


def load():
    t = SRC.read_text(encoding="utf-8")
    return json.loads(t[t.index("["): t.rindex("]") + 1])


async def main():
    recs = load()
    conn = await asyncpg.connect(DATABASE_URL)
    await conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
    for i, r in enumerate(recs, 1):
        await upsert(conn, {"name": r["n"], "category": r["c"], "penalty": r["p"], "aliases": r["a"]})
        if i % 50 == 0:
            print(f"  {i}/{len(recs)}")
    print("seeded", len(recs), "ингредиентов")
    await conn.close()

asyncio.run(main())
