"""Настройки владельца Telegram. Справочник ингредиентов общий с оценкой."""
import json
from typing import Annotated
from urllib.parse import parse_qsl

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .auth import current_user
from .config import DEV_MODE

router = APIRouter(prefix="/api/v1/profile")
Identifier = Annotated[int, Field(strict=True, gt=0, lt=2**63)]
Selection = Annotated[list[Identifier], Field(max_length=1000)]


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allergens: Selection
    restrictions: Selection
    unwanted: Selection


async def features(db):
    return {
        "allergens": [dict(r) for r in await db.fetch("SELECT id,name FROM allergens ORDER BY id")],
        "restrictions": [dict(r) for r in await db.fetch("SELECT id,name FROM restrictions ORDER BY id")],
    }


def identity(request: Request):
    # current_user уже проверил подпись. В DEV_MODE заголовок Telegram может быть неподписан.
    if DEV_MODE and request.headers.get("x-dev-user"):
        return {}
    fields = dict(parse_qsl(request.headers["x-telegram-init-data"], keep_blank_values=True))
    user = json.loads(fields["user"])
    return {k: user[k] for k in ("first_name", "username", "photo_url") if user.get(k)}


async def preferences(db, uid):
    return dict(await db.fetchrow("""
        SELECT ARRAY(SELECT allergen_id FROM user_allergens WHERE user_id=$1 ORDER BY 1) allergens,
               ARRAY(SELECT restriction_id FROM user_restrictions WHERE user_id=$1 ORDER BY 1) restrictions,
               ARRAY(SELECT ingredient_id FROM user_unwanted_ingredients WHERE user_id=$1 ORDER BY 1) unwanted
    """, uid))


@router.get("")
async def profile(request: Request, uid: int = Depends(current_user)):
    async with request.app.state.pool.acquire() as db, db.transaction(isolation="repeatable_read"):
        # Архивные позиции можно снять, но нельзя выбрать заново.
        items = await db.fetch("""
            SELECT id,name,e_number AS code,archived,
                   ARRAY(SELECT alias_text FROM ingredient_alias
                         WHERE ingredient_id=i.id AND NOT is_primary ORDER BY id) aliases
            FROM ingredient i WHERE NOT archived OR id IN (
                SELECT ingredient_id FROM user_unwanted_ingredients WHERE user_id=$1)
            ORDER BY id""", uid)
        return {"user": identity(request), "selected": await preferences(db, uid),
                "unwanted": list(map(dict, items)), **await features(db)}


async def validate(db, table, ids, uid=None):
    if not ids:
        return
    # Имена таблиц задаются только кодом сервера.
    query = f"SELECT id FROM {table} WHERE id=ANY($1::bigint[])"
    args = [ids]
    if table == "ingredient":
        query += """ AND (NOT archived OR id IN (
            SELECT ingredient_id FROM user_unwanted_ingredients WHERE user_id=$2))"""
        args.append(uid)
    if len(await db.fetch(query + " FOR SHARE", *args)) != len(ids):
        raise HTTPException(422, "Позиция недоступна. Проверьте выбор.")


@router.put("")
async def save(request: Request, data: Preferences, uid: int = Depends(current_user)):
    groups = [
        ("user_allergens", "allergens", sorted(set(data.allergens))),
        ("user_restrictions", "restrictions", sorted(set(data.restrictions))),
        ("user_unwanted_ingredients", "ingredient", sorted(set(data.unwanted))),
    ]
    async with request.app.state.pool.acquire() as db, db.transaction():
        # Две параллельные записи не должны объединить разные версии профиля.
        await db.fetchval("SELECT telegram_id FROM users WHERE telegram_id=$1 FOR UPDATE", uid)
        for _, table, ids in groups:
            await validate(db, table, ids, uid)
        for link, _, ids in groups:
            await db.execute(f"DELETE FROM {link} WHERE user_id=$1", uid)
            await db.execute(f"INSERT INTO {link} SELECT $1, unnest($2::bigint[])", uid, ids)
        return await preferences(db, uid)
