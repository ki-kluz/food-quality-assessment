"""Заливает справочник из db/ingredients.js (тот же файл использует демо-режим фронта).
    docker compose exec api python -m app.seed
Повторный запуск безопасен: записи обновляются."""
import asyncio, asyncpg, json, pathlib, re
from .config import DATABASE_URL, INGREDIENTS_JS
from .catalog import upsert
from .schema import initialize, initial_links

SRC = INGREDIENTS_JS


def load():
    t = SRC.read_text(encoding="utf-8")
    return json.loads(t[t.index("["): t.rindex("]") + 1])


async def main():
    recs = load()
    conn = await asyncpg.connect(DATABASE_URL)
    await initialize(conn)
    fresh = not await conn.fetchval("SELECT EXISTS (SELECT FROM ingredient)")
    for i, r in enumerate(recs, 1):
        await upsert(conn, {"name": r["n"], "category": r["c"], "penalty": r["p"], "aliases": r["a"]})
        if i % 50 == 0:
            print(f"  {i}/{len(recs)}")
    # У прежних установок upsert оставляет старые синонимы фруктозы.
    await conn.execute("""
        DELETE FROM ingredient_alias a USING ingredient i
        WHERE a.ingredient_id = i.id AND i.name = 'фруктоза' AND NOT a.is_primary
          AND a.alias_text = ANY($1::text[])
    """, [
        "сироп топинамбура", "топинамбур", "сироп агавы",
        "сироп агава", "агава", "сироп рисовый",
        "рисовый сироп", "сироп из ячменного солода", "солодовый сироп",
        "мальтозный сироп", "сироп мальтозы", "мальтоза",
        "сироп кленовый", "кленовый сироп", "сироп яблочный",
        "сироп финиковый", "финиковый сироп", "сироп из фиников",
        "финиковая паста", "паста финиковая", "сироп виноградный",
        "виноградный сок концентрированный",
    ])
    if fresh:
        await initial_links(conn)
    print("seeded", len(recs), "ингредиентов")
    await conn.close()

asyncio.run(main())
