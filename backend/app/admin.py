"""Панель FoodQA. Только агрегаты и справочники, без чужих историй."""
import asyncio
import re

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from . import matcher
from .auth import admin_user
from .config import ADMIN_IDS
from .embed import embed, vec

router = APIRouter(prefix="/api/v1/admin", dependencies=[Depends(admin_user)])


class Category(BaseModel):
    id: int | None = None
    n: str = Field(min_length=1, max_length=100)
    w: float = Field(ge=0, le=100)


class Ingredient(BaseModel):
    id: int | None = None
    n: str = Field(min_length=1, max_length=255)
    cats: list[int] = Field(min_length=1, max_length=100)
    p: float = Field(ge=0, le=100)
    aliases: list[str] = Field(default_factory=list, max_length=500)
    code: str = Field(default="", max_length=16)


class Access(BaseModel):
    blocked: bool


def clean(value):
    name = value.strip().lower()
    if not name or len(name) > 255 or "\x00" in name:
        raise HTTPException(422, "Проверьте название и синонимы")
    return name


@router.get("/catalog")
async def catalog(request: Request):
    async with request.app.state.pool.acquire() as db, db.transaction(isolation="repeatable_read"):
        cats = await db.fetch("SELECT id,name AS n,weight AS w FROM ingredient_category ORDER BY id")
        items = await db.fetch("""
            SELECT id,name AS n,base_penalty AS p,coalesce(e_number,'') AS code,
              ARRAY(SELECT category_id FROM ingredient_category_link WHERE ingredient_id=i.id ORDER BY category_id) cats,
              ARRAY(SELECT alias_text FROM ingredient_alias WHERE ingredient_id=i.id
                    AND NOT is_primary ORDER BY id) aliases
            FROM ingredient i WHERE NOT archived ORDER BY id""")
    return {"categories": list(map(dict, cats)), "items": list(map(dict, items))}


@router.post("/category")
async def category(request: Request, data: Category):
    db = request.app.state.pool
    name = clean(data.n)
    try:
        if data.id is None:
            cid = await db.fetchval("INSERT INTO ingredient_category(name,weight) VALUES($1,$2) RETURNING id",
                                    name, data.w)
        else:
            cid = await db.fetchval("UPDATE ingredient_category SET name=$1,weight=$2 WHERE id=$3 RETURNING id",
                                    name, data.w, data.id)
    except asyncpg.UniqueViolationError:
        raise HTTPException(409, "Такая категория уже есть")
    if cid is None:
        raise HTTPException(404, "Категория не найдена")
    return {"id": cid, "n": name, "w": data.w}


@router.post("/ingredient")
async def ingredient(request: Request, data: Ingredient):
    name = clean(data.n)
    code = data.code.strip().upper().replace("Е", "E")
    if code and not re.fullmatch(r"E\d{3,4}[A-Z]?", code):
        raise HTTPException(422, "Проверьте Е-код")
    names = list(dict.fromkeys([name, *(clean(a) for a in data.aliases)]))
    if code and code.lower() not in names:
        names.append(code.lower())
    cats = sorted(set(data.cats))
    try:
        async with request.app.state.pool.acquire() as db, db.transaction():
            if data.id is None:
                iid = await db.fetchval("""
                    INSERT INTO ingredient(name,base_penalty,is_additive,e_number) VALUES($1,$2,$3,$4)
                    ON CONFLICT(name) DO UPDATE SET archived=false,base_penalty=$2,is_additive=$3,e_number=$4
                    WHERE ingredient.archived RETURNING id""", name, data.p, bool(code), code or None)
                if iid is None:
                    raise HTTPException(409, "Ингредиент уже существует")
            else:
                iid = await db.fetchval("""
                    UPDATE ingredient SET name=$1,base_penalty=$2,is_additive=$3,e_number=$4
                    WHERE id=$5 AND NOT archived RETURNING id""", name, data.p, bool(code), code or None, data.id)
                if iid is None:
                    raise HTTPException(404, "Ингредиент уже удалён")
            await db.execute("DELETE FROM ingredient_category_link WHERE ingredient_id=$1", iid)
            await db.executemany("INSERT INTO ingredient_category_link VALUES($1,$2)", [(iid,c) for c in cats])
            await db.execute("DELETE FROM ingredient_alias WHERE ingredient_id=$1 AND NOT(alias_text=ANY($2::text[]))",
                             iid, names)
            existing = await db.fetch("UPDATE ingredient_alias SET is_primary=(alias_text=$2) WHERE ingredient_id=$1 RETURNING alias_text", iid, name)
            missing = [n for n in names if n not in {r[0] for r in existing}]
            if missing:
                vectors = await asyncio.to_thread(embed, missing)
                await db.executemany("""
                    INSERT INTO ingredient_alias(ingredient_id,alias_text,language,is_primary,embedding)
                    VALUES($1,$2,'ru',$3,$4::vector)""",
                    [(iid, n, n == name, vec(v)) for n,v in zip(missing,vectors,strict=True)])
    except asyncpg.UniqueViolationError:
        raise HTTPException(409, "Название уже занято")
    except asyncpg.ForeignKeyViolationError:
        raise HTTPException(422, "Неизвестная категория")
    matcher.reset()
    return {"id": iid, "n": name, "p": data.p, "code": code, "cats": cats, "aliases": names[1:]}


@router.post("/remove")
async def remove(request: Request, ids: list[int]):
    if not ids:
        raise HTTPException(422, "Выберите ингредиенты")
    async with request.app.state.pool.acquire() as db, db.transaction():
        await db.execute("UPDATE ingredient SET archived=true WHERE id=ANY($1::bigint[])", ids)
        await db.execute("DELETE FROM ingredient_alias WHERE ingredient_id=ANY($1::bigint[])", ids)
        await db.execute("DELETE FROM ingredient_category_link WHERE ingredient_id=ANY($1::bigint[])", ids)
    matcher.reset()
    return {"ok": True}


@router.get("/users")
async def users(request: Request, uid: int = Depends(admin_user)):
    rows = await request.app.state.pool.fetch("""
        SELECT u.telegram_id, b.telegram_id IS NOT NULL
        FROM users u LEFT JOIN blocked_users b USING(telegram_id) ORDER BY u.telegram_id""")
    return [{"id": str(x), "me": x == uid, "admin": x in ADMIN_IDS, "blocked": blocked and x not in ADMIN_IDS}
            for x, blocked in rows]


@router.put("/users/{tgid}")
async def access(tgid: int, data: Access, request: Request):
    if tgid in ADMIN_IDS:
        raise HTTPException(403, "Нельзя ограничить доступ администратора")
    async with request.app.state.pool.acquire() as db, db.transaction():
        if not await db.fetchval("SELECT 1 FROM users WHERE telegram_id=$1 FOR UPDATE", tgid):
            raise HTTPException(404, "Пользователь не найден")
        if data.blocked:
            await db.execute("INSERT INTO blocked_users VALUES($1) ON CONFLICT DO NOTHING", tgid)
        else:
            await db.execute("DELETE FROM blocked_users WHERE telegram_id=$1", tgid)
    return data
