import re
from collections.abc import Callable

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from foodqa.api.history import Owner
from foodqa.application.admin import BadCatalog, BadRules, parse_catalog, parse_rules
from foodqa.infrastructure.admin import import_catalog, read_catalog, update_rules


MAX_BODY = 1024 * 1024
APPLIED = {"message": "Изменения применены"}


def parse_admin_ids(value: str | None) -> frozenset[int]:
    if not value or not value.strip():
        return frozenset()
    items = [part.strip() for part in value.split(",")]
    if any(not re.fullmatch(r"[1-9][0-9]{0,15}", item) or int(item) >= 2**52 for item in items):
        raise ValueError("Invalid FOODQA_ADMIN_TELEGRAM_IDS")
    return frozenset(map(int, items))


class AdminRequestError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status = status
        self.error = {"code": code, "message": message}


def admin_error(request: Request, exc: AdminRequestError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"error": exc.error})


async def json_text(request: Request, invalid: Callable[[int], Exception]) -> str:
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
        raise invalid(1)
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > MAX_BODY:
            raise AdminRequestError(413, "REQUEST_TOO_LARGE", "Файл превышает 1 МиБ. Уменьшите объём данных.")
        data.extend(chunk)
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise invalid(data.count(b"\n", 0, exc.start) + 1) from exc


def admin_router(dsn: str | None, admin_ids: frozenset[int]) -> APIRouter:
    def require_admin(owner: Owner):
        if owner not in admin_ids:
            raise AdminRequestError(403, "ADMIN_REQUIRED", "Доступ разрешён только администратору.")

    router = APIRouter(prefix="/api/v1/admin", dependencies=[Depends(require_admin)])

    @router.get("/catalog")
    def get_catalog():
        return read_catalog(dsn)

    @router.post("/catalog/import")
    async def upload(request: Request):
        try:
            source = await json_text(request, BadCatalog)
            records = await run_in_threadpool(parse_catalog, source)
            await run_in_threadpool(import_catalog, dsn, records)
        except BadCatalog as exc:
            return JSONResponse(status_code=422, content={"error": {
                "code": "INVALID_CATALOG", "message": "Неверная структура файла", "line": exc.line,
            }})
        return APPLIED

    @router.put("/rules")
    async def save(request: Request):
        try:
            source = await json_text(request, lambda _line: BadRules())
            rules = await run_in_threadpool(parse_rules, source)
            await run_in_threadpool(update_rules, dsn, rules)
        except BadRules:
            raise AdminRequestError(422, "INVALID_RULES", "Проверьте значения правил и повторите сохранение.")
        return APPLIED

    return router
