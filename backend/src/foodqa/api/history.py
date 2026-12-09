from typing import Annotated

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from pydantic import AwareDatetime, BaseModel

from foodqa.api.telegram import InvalidInitData
from foodqa.infrastructure import history


class HistoryEntry(BaseModel):
    id: str
    created_at: AwareDatetime
    score: int
    ingredients: list[str]


class HistoryDetail(HistoryEntry):
    raw_input: str


class HistoryCursor(BaseModel):
    before_time: AwareDatetime
    before_id: str


class HistoryPage(BaseModel):
    items: list[HistoryEntry]
    next_cursor: HistoryCursor | None


def current_owner(request: Request) -> int:
    owner = getattr(request.state, "telegram_user_id", None)
    if owner is None:
        raise InvalidInitData
    return owner


Owner = Annotated[int, Depends(current_owner)]
EntryId = Annotated[int, Path(ge=1, le=2**63 - 1)]
CursorId = Annotated[int, Query(ge=1, le=2**63 - 1)]


def history_router(dsn: str | None) -> APIRouter:
    router = APIRouter(prefix="/api/v1/history")

    @router.get("", response_model=HistoryPage)
    def list_history(owner: Owner, before_time: AwareDatetime | None = None,
                     before_id: CursorId | None = None):
        if (before_time is None) != (before_id is None):
            raise HTTPException(422, "Укажите обе части курсора.")
        cursor = (before_time, before_id) if before_time is not None else None
        with psycopg.connect(dsn, connect_timeout=5) as connection:
            rows = history.list_assessments(connection, owner, cursor)
        items = rows[:history.PAGE_SIZE]
        next_cursor = None
        if len(rows) > history.PAGE_SIZE:
            last = items[-1]
            next_cursor = HistoryCursor(before_time=last["created_at"], before_id=last["id"])
        return HistoryPage(items=items, next_cursor=next_cursor)

    @router.get("/{entry_id}", response_model=HistoryDetail)
    def read_history(owner: Owner, entry_id: EntryId):
        with psycopg.connect(dsn, connect_timeout=5) as connection:
            entry = history.get_assessment(connection, owner, entry_id)
        if entry is None:
            raise HTTPException(404, "Проверка не найдена.")
        return entry

    @router.delete("/{entry_id}", status_code=204)
    def remove_history(owner: Owner, entry_id: EntryId) -> Response:
        with psycopg.connect(dsn, connect_timeout=5) as connection:
            if not history.delete_assessment(connection, owner, entry_id):
                raise HTTPException(404, "Проверка не найдена.")
        return Response(status_code=204)

    @router.delete("", status_code=204)
    def remove_all_history(owner: Owner) -> Response:
        with psycopg.connect(dsn, connect_timeout=5) as connection:
            history.clear_assessments(connection, owner)
        return Response(status_code=204)

    return router
