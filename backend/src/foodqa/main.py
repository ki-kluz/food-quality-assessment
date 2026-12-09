import os
from functools import cache
from pathlib import Path

import psycopg
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from foodqa.api.telegram import protect_api
from foodqa.api.text import create_api, invalid_text, unrecognized_text
from foodqa.domain import InvalidCompositionError, UnrecognizedCompositionError, assess_text
from foodqa.infrastructure.catalog import demo_references, find_reference


def create_app(dsn: str | None = None, *, auth_mode: str = "local",
               bot_token: str | None = None) -> FastAPI:
    if auth_mode not in {"local", "telegram"}:
        raise ValueError("FOODQA_AUTH_MODE must be local or telegram")
    if auth_mode == "local" and bot_token is not None:
        raise ValueError("Unset FOODQA_BOT_TOKEN to use the local demo")
    if auth_mode == "telegram" and not (bot_token and bot_token.strip()):
        raise ValueError("FOODQA_BOT_TOKEN is required in telegram mode")

    if dsn is None:
        lookup = demo_references().get

        def assess(text: str):
            return assess_text(text, lookup)
    else:
        def assess(text: str):
            with psycopg.connect(dsn, connect_timeout=5) as connection:
                connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")

                @cache
                def lookup(name: str):
                    return find_reference(connection, name)

                return assess_text(text, lookup)

    app = create_api(assess)
    if auth_mode == "telegram":
        protect_api(app, bot_token)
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
                      bot_token=token)


app = app_from_environment()
