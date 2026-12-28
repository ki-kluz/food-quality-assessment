"""Единое обновление существующей БД при запуске API и импорте каталога."""
from .config import SCHEMA_FILE


async def initial_links(db):
    await db.execute(SCHEMA_FILE.with_name("profile_links.sql").read_text(encoding="utf-8"))


async def initialize(db):
    async with db.transaction():
        upgrade = await db.fetchval("SELECT to_regclass(quote_ident(current_schema()) || '.ingredient_allergens') IS NULL")
        await db.execute(SCHEMA_FILE.read_text(encoding="utf-8"))
        if upgrade:
            await initial_links(db)
