"""Персональная проверка сохранённых позиций без повторного анализа."""
from collections import defaultdict
from typing import Annotated

from fastapi import Body, APIRouter, Depends, HTTPException, Path, Request

from .auth import current_user
from .profile import Identifier, preferences
from .service import scored_rows

router = APIRouter(prefix="/api/v1")


def match(items, reasons):
    known = {}
    for item in scored_rows(items):
        iid = item["ingredient_id"]
        if iid and iid not in known:
            known[iid] = item["ingredient"]
    if not known:
        return {"state": "unavailable"}
    found = [{"id": iid, "name": name, "reasons": reasons[iid]}
             for iid, name in known.items() if iid in reasons]
    return {"state": "checked", "matches": found}


async def resolve(db, uid, ids):
    # Один снимок настроек и справочника для всей страницы истории.
    selected = await preferences(db, uid)
    rows = await db.fetch("""
        SELECT a.id AS aid, t.id, t.name, t.parent_item_id, t.ingredient_id, i.name AS ingredient
        FROM assessment a LEFT JOIN assessment_item t ON t.assessment_id=a.id
        LEFT JOIN ingredient i ON i.id=t.ingredient_id
        WHERE a.user_id=$1 AND a.id=ANY($2::bigint[]) ORDER BY a.id,t.position
    """, uid, ids)
    groups = defaultdict(list)
    for row in rows:
        groups[row["aid"]].append(row)
    if not any(selected.values()):
        return {aid: {"state": "empty"} for aid in groups}

    reasons = defaultdict(list)
    links = await db.fetch("""
        SELECT ingredient_id, 'allergen' AS kind, a.name
        FROM ingredient_allergens JOIN allergens a ON a.id=allergen_id
        WHERE allergen_id=ANY($1::bigint[])
        UNION ALL
        SELECT ingredient_id, 'restriction', r.name
        FROM ingredient_restrictions JOIN restrictions r ON r.id=restriction_id
        WHERE restriction_id=ANY($2::bigint[])
        UNION ALL
        SELECT id, 'unwanted', name FROM ingredient WHERE id=ANY($3::bigint[])
        ORDER BY 2,3
    """, selected["allergens"], selected["restrictions"], selected["unwanted"])
    for iid, kind, name in links:
        reasons[iid].append({"kind": kind, "name": name})
    return {aid: match(items, reasons) for aid, items in groups.items()}


async def lookup(request, uid, ids):
    async with request.app.state.pool.acquire() as db, db.transaction(isolation="repeatable_read"):
        return await resolve(db, uid, ids)


@router.get("/scans/{aid}/matches")
async def single(request: Request, aid: Annotated[int, Path(gt=0, lt=2**63)],
                 uid: int = Depends(current_user)):
    result = await lookup(request, uid, [aid])
    if aid not in result:
        raise HTTPException(404, "Проверка не найдена")
    return result[aid]


@router.post("/history/matches")
async def page(request: Request, ids: Annotated[list[Identifier], Body(max_length=100)],
               uid: int = Depends(current_user)):
    return await lookup(request, uid, ids)
