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


@srs("FR-077", "FR-098")
def test_upgrade_preserves_legacy_score(isolated):
    """Миграция весов сохраняет прежний балл и штрафы ингредиентов."""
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
        finally:
            await transaction.rollback()
            await conn.close()

    asyncio.run(check())


def test_upgrade_profile(isolated):
    from app.config import SCHEMA_FILE
    from app.schema import initialize

    async def check():
        conn = await asyncpg.connect(isolated)
        transaction = conn.transaction()
        await transaction.start()
        try:
            # The unchanged prefix is the 1.2 schema. Keep public.vector visible.
            await conn.execute("CREATE SCHEMA sprint_test; SET LOCAL search_path=sprint_test,public")
            await conn.execute(SCHEMA_FILE.read_text().split("-- FoodQA 1.3")[0])
            await conn.execute("""
                INSERT INTO ingredient(name) VALUES ('молоко');
                INSERT INTO users VALUES (43);
                INSERT INTO assigned_admins VALUES (43);
                INSERT INTO assessment(user_id,score,status) VALUES (43,100,'EVALUATED');
                INSERT INTO assessment_item(assessment_id,position,name,ingredient_id)
                VALUES (1,0,'молоко',1);
            """)
            await initialize(conn)
            assert await conn.fetchval("SELECT count(*) FROM ingredient_allergens") == 1
            await conn.execute("DELETE FROM ingredient_allergens; INSERT INTO user_allergens VALUES(43,1)")
            await initialize(conn)
            for table in ("assigned_admins", "assessment_item", "user_allergens", "ingredient_restrictions"):
                assert await conn.fetchval(f"SELECT count(*) FROM {table}") == 1
            assert not await conn.fetchval("SELECT count(*) FROM ingredient_allergens")
            assert await conn.fetchval("SELECT score FROM assessment") == 100
            with pytest.raises(asyncpg.UniqueViolationError):
                async with conn.transaction():
                    await conn.execute("INSERT INTO user_allergens VALUES(43,1)")
            with pytest.raises(asyncpg.ForeignKeyViolationError):
                async with conn.transaction():
                    await conn.execute("INSERT INTO user_unwanted_ingredients VALUES(43,99)")
        finally:
            await transaction.rollback()
            await conn.close()

    asyncio.run(check())
