"""Export legacy weights for review or apply a complete reviewed JSON list."""

import argparse
import asyncio
import json
import sys

import asyncpg
from .config import DATABASE_URL


async def migrate(conn, reviewed=None):
    async with conn.transaction():
        if reviewed is not None:
            await conn.execute(
                "LOCK TABLE ingredient_category IN ACCESS EXCLUSIVE MODE"
            )
        if await conn.fetchval("""SELECT EXISTS(SELECT 1 FROM pg_constraint
                WHERE conrelid='ingredient_category'::regclass
                AND conname='ingredient_category_weight_percent')"""):
            raise ValueError("Веса уже в процентах")
        current = [
            dict(row, percent=None)
            for row in await conn.fetch(
                "SELECT id, name, weight FROM ingredient_category ORDER BY id"
            )
        ]
        if reviewed is None:
            return current
        if not isinstance(reviewed, list) or len(reviewed) != len(current):
            raise ValueError("Проверьте число категорий")
        for original, row in zip(current, reviewed):
            if not isinstance(row, dict) or dict(row, percent=None) != original:
                raise ValueError(
                    f"Изменена категория {original['name']} или её исходный вес"
                )
            value = row.get("percent")
            if type(value) not in (int, float) or not 0 <= value <= 100:
                raise ValueError(f"Укажите percent от 0 до 100 для {original['name']}")
        await conn.executemany(
            "UPDATE ingredient_category SET weight=$1 WHERE id=$2",
            [(row["percent"], row["id"]) for row in reviewed],
        )
        await conn.execute("""ALTER TABLE ingredient_category ALTER COLUMN weight SET DEFAULT 100,
            ADD CONSTRAINT ingredient_category_weight_percent CHECK (weight BETWEEN 0 AND 100)""")


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply", action="store_true", help="Read reviewed JSON from stdin"
    )
    apply = parser.parse_args().apply
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        if apply:
            rows = json.load(sys.stdin)
            if not isinstance(rows, list):
                raise ValueError("Ожидается список категорий")
            await migrate(conn, rows)
        else:
            print(json.dumps(await migrate(conn), ensure_ascii=False, indent=2))
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
