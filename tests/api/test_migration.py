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
