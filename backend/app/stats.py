"""Статистика по снимкам позиций, без повторного расчёта балла."""
import calendar
from collections import Counter
from datetime import datetime
from itertools import groupby
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from .auth import current_user
from .config import UNRATED_SHARE
from .service import scored_rows, unknown_share

router = APIRouter(prefix="/api/v1/profile")


def bucket(date, period):
    if period == "day":
        return date.hour
    if period == "month":
        return date.day
    return date.year * 12 + date.month - 1


def chart(counts, now, period):
    if period == "day":
        keys = range(24)
    elif period == "month":
        keys = range(1, calendar.monthrange(now.year, now.month)[1] + 1)
    else:
        keys = range(min(counts), bucket(now, period) + 1)
    return [{"label": f"{i % 12 + 1:02}.{i // 12}" if period == "all" else f"{i:02}",
             "count": counts[i]} for i in keys]


def frequent(counter):
    if not counter:
        return None
    name = min(counter, key=lambda k: (-counter[k], k))
    return {"name": name, "count": counter[name]}


def summarize(rows, now, period):
    counts, categories, charged = Counter(), Counter(), Counter()
    names = {}
    total = points = 0
    ranges = [0, 0, 0]
    for _, group in groupby(rows, key=lambda r: r["aid"]):
        items = list(group)
        if unknown_share(items) >= UNRATED_SHARE:
            continue
        first = items[0]
        score = first["score"]
        total += 1
        points += score
        ranges[0 if score >= 80 else 1 if score >= 50 else 2] += 1
        counts[bucket(first["created_at"].astimezone(now.tzinfo), period)] += 1
        known = [r for r in scored_rows(items) if r["ingredient_id"]]
        categories.update({name for r in known for name in r["category_names"]})
        charged.update({r["ingredient_id"] for r in known if (r["penalty"] or 0) > 0})
        names.update({r["ingredient_id"]: r["ingredient"] for r in known})
    top = frequent(charged)
    if top:
        top["name"] = names[top["name"]]
    return {"total": total, "average": (2 * points + total) // (2 * total) if total else None,
            "ranges": ranges, "bars": chart(counts, now, period) if total else [],
            "category": frequent(categories), "ingredient": top}


@router.get("/stats")
async def stats(request: Request, period: Literal["day", "month", "all"] = "month",
                tz: str = Query("Europe/Moscow", max_length=80), uid: int = Depends(current_user)):
    try:
        now = datetime.now(ZoneInfo(tz))
    except (ValueError, ZoneInfoNotFoundError):
        raise HTTPException(422, "Неизвестный часовой пояс")
    day = now.replace(hour=0, minute=0, second=0, microsecond=0, fold=0)
    start = {"day": day, "month": day.replace(day=1), "all": None}[period]
    rows = await request.app.state.pool.fetch("""
        SELECT a.id AS aid, a.score, a.created_at, t.id, t.parent_item_id, t.name,
               t.ingredient_id, t.category_names, t.penalty, i.name AS ingredient
        FROM assessment a JOIN assessment_item t ON t.assessment_id=a.id
        LEFT JOIN ingredient i ON i.id=t.ingredient_id
        WHERE a.user_id=$1 AND ($2::timestamptz IS NULL OR a.created_at >= $2)
              AND a.created_at <= $3 ORDER BY a.id, t.position
    """, uid, start, now)
    return summarize(rows, now, period)
