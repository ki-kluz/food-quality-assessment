import os
from functools import cache
from pathlib import Path

import psycopg
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from foodqa.api.admin import AdminRequestError, admin_error, admin_router, parse_admin_ids
from foodqa.api.history import history_router
from foodqa.api.photo import PHOTO_URL, PhotoProcessor, photo_router
from foodqa.api.telegram import InvalidInitData, invalid_init_data, protect_api
from foodqa.api.text import create_api, invalid_text, unrecognized_text
from foodqa.domain import InvalidCompositionError, UnrecognizedCompositionError, assess_text
from foodqa.infrastructure.catalog import demo_references, find_reference
from foodqa.infrastructure.history import save_assessment


def unavailable_database(request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=503, content={"error": {
        "code": "STORAGE_UNAVAILABLE",
        "message": "Не удалось завершить запрос. Попробуйте ещё раз.",
    }})


def create_app(dsn: str | None = None, *, auth_mode: str = "local",
               bot_token: str | None = None, admin_ids: frozenset[int] = frozenset(),
               photo_processor: PhotoProcessor | None = None) -> FastAPI:
    if auth_mode not in {"local", "telegram"}:
        raise ValueError("FOODQA_AUTH_MODE must be local or telegram")
    if auth_mode == "local" and bot_token is not None:
        raise ValueError("Unset FOODQA_BOT_TOKEN to use the local demo")
    if auth_mode == "telegram" and not (bot_token and bot_token.strip()):
        raise ValueError("FOODQA_BOT_TOKEN is required in telegram mode")

    if auth_mode == "telegram" and not dsn:
        raise ValueError("FOODQA_DATABASE_URL is required in telegram mode")

    if dsn is None:
        lookup = demo_references().get

        def assess(text: str, owner: int | None):
            return assess_text(text, lookup)
    else:
        def assess(text: str, owner: int | None):
            with psycopg.connect(dsn, connect_timeout=5) as connection:
                if owner is None:
                    connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                else:
                    connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")

                @cache
                def lookup(name: str):
                    return find_reference(connection, name)

                result = assess_text(text, lookup)
                if owner is not None:
                    save_assessment(connection, owner, text, result)
                return result

    app = create_api(assess)
    if auth_mode == "telegram":
        protect_api(app, bot_token)
    app.add_exception_handler(InvalidInitData, invalid_init_data)
    app.add_exception_handler(psycopg.Error, unavailable_database)
    app.add_exception_handler(AdminRequestError, admin_error)
    app.include_router(photo_router(photo_processor))
    app.include_router(history_router(dsn))
    app.include_router(admin_router(dsn, admin_ids))

    @app.middleware("http")
    async def prevent_private_response_caching(request: Request, call_next) -> Response:
        response = await call_next(request)
        if request.url.path == PHOTO_URL or request.url.path.startswith(("/api/v1/history", "/api/v1/admin")):
            response.headers["Cache-Control"] = "no-store"
        return response

    app.add_exception_handler(InvalidCompositionError, invalid_text)
    app.add_exception_handler(UnrecognizedCompositionError, unrecognized_text)
    frontend = Path(__file__).resolve().parents[3] / "frontend"
    app.mount("/", StaticFiles(directory=frontend, html=True), name="mini-app")
    return app


def app_from_environment() -> FastAPI:
    token = os.environ.get("FOODQA_BOT_TOKEN")
    default_mode = "local" if token is None else "telegram"
    return create_app(os.environ.get("FOODQA_DATABASE_URL"),
                      auth_mode=os.environ.get("FOODQA_AUTH_MODE", default_mode),
                      bot_token=token, admin_ids=parse_admin_ids(os.environ.get("FOODQA_ADMIN_TELEGRAM_IDS")))


app = app_from_environment()
