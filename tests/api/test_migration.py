import asyncio

import asyncpg
import pytest
from app.migrate_weights import migrate
from support import srs


@srs("FR-096", "FR-098")
def test_weight_migration(isolated):
    async def check():
        conn = await asyncpg.connect(isolated)
        try:
            await conn.execute("""
              CREATE TEMP TABLE ingredient_category(id serial PRIMARY KEY, name text, weight float8 DEFAULT 1);
              INSERT INTO ingredient_category(name,weight) VALUES ('a',1), ('b',1.5), ('c',80);
            """)
            old = await migrate(conn)
            reviewed = [dict(r, percent=w) for r, w in zip(old, [100, 75, 80])]
            for invalid in (
                old,
                reviewed[:1],
                reviewed[::-1],
                reviewed[:-1] + [dict(old[-1], percent=101)],
            ):
                with pytest.raises(ValueError):
                    await migrate(conn, invalid)
                assert await migrate(conn) == old
            await migrate(conn, reviewed)
            await conn.execute("INSERT INTO ingredient_category(name) VALUES ('d')")
            assert [
                r[0]
                for r in await conn.fetch(
                    "SELECT weight FROM ingredient_category ORDER BY id"
                )
            ] == [100, 75, 80, 100]
            with pytest.raises(asyncpg.CheckViolationError):
                await conn.execute("UPDATE ingredient_category SET weight=-1")
            with pytest.raises(ValueError):
                await migrate(conn, reviewed)
        finally:
            await conn.close()

    asyncio.run(check())


@srs("FR-039", "FR-077", "FR-098")
def test_upgrade_preserves_legacy_score(isolated):
    """Отдельная схема имитирует старую оценку М, записанную без raw_input."""
    from app.config import SCHEMA_FILE
    from app.service import get_result

    async def check():
        conn = await asyncpg.connect(isolated)
        schema = SCHEMA_FILE.read_text(encoding="utf-8")
        try:
            transaction = conn.transaction()
            await transaction.start()
            await conn.execute("""
                CREATE SCHEMA upgrade_test;
                SET LOCAL search_path = upgrade_test, public;
                CREATE TABLE ingredient_category(
                    id bigserial PRIMARY KEY, name varchar(100) NOT NULL UNIQUE,
                    weight float8 NOT NULL DEFAULT 1);
                INSERT INTO ingredient_category(name) VALUES ('сладкое');
                CREATE TABLE users(telegram_id bigint PRIMARY KEY);
                INSERT INTO users VALUES (43);
                CREATE TABLE assessment(
                    id bigserial PRIMARY KEY, user_id bigint REFERENCES users(telegram_id),
                    score int NOT NULL, status varchar(16) NOT NULL, explanation text,
                    created_at timestamptz NOT NULL DEFAULT now());
                INSERT INTO assessment(user_id,score,status) VALUES (43,91,'EVALUATED');
                CREATE TABLE ingredient (LIKE public.ingredient INCLUDING ALL);
                CREATE TABLE assessment_item (LIKE public.assessment_item INCLUDING ALL);
                INSERT INTO ingredient(id,name) VALUES (1,'молоко'), (2,'сахар'), (3,'соль');
                INSERT INTO assessment_item(id,assessment_id,position,name,penalty,ingredient_id)
                    VALUES (1,1,0,'молоко',0,1),(2,1,1,'сахар',8,2),(3,1,2,'соль',1,3);
            """)
            with pytest.raises(asyncpg.RaiseError, match="Legacy weights"):
                async with conn.transaction():
                    await conn.execute(schema)
            reviewed = await migrate(conn)
            reviewed[0]["percent"] = 100
            await migrate(conn, reviewed)
            await conn.execute(schema)
            await conn.execute(schema)
            old = await get_result(conn, 1, 43)
            assert old["score"] == 91
            assert [item["pen"] for item in old["negatives"]] == [8, 1]
            assert await conn.fetchval("SELECT raw_input IS NULL FROM assessment WHERE id=1")
        finally:
            await transaction.rollback()
            await conn.close()

    asyncio.run(check())
