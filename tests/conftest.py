"""Сбор метаданных и изоляция окружения. Маркер указывает проверяемое свойство."""

import csv
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT.parent / "backend"), str(ROOT)]
from support import users

REPORT = {}
RESULTS = {}


def pytest_collection_finish(session):
    for item in session.items:
        ids = {req for mark in item.iter_markers("srs") for req in mark.args}
        REPORT[item.nodeid] = sorted(ids)


def pytest_runtest_logreport(report):
    if report.failed or report.skipped or report.when == "call":
        RESULTS[report.nodeid] = report.outcome


def pytest_sessionfinish(session, exitstatus):
    if path := os.getenv("FOODQA_REPORT"):
        with open(path, "w", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["pytest", "SRS", "result"])
            for name, ids in REPORT.items():
                writer.writerow([name, " ".join(ids), RESULTS.get(name, "collected")])


@pytest.fixture
def uid():
    return next(users)


@pytest.fixture(scope="session")
def isolated():
    tmp = os.getenv("FOODQA_TEMP_DB")
    if not tmp:
        pytest.skip("Нужен временный кластер. Запустите python3 tests/run.py all")
    from app import config

    assert config.DEV_MODE and config.DATABASE_URL == f"postgresql:///lab_evidence?host={tmp}&port=54187"
    assert Path(tmp, "data/postmaster.pid").is_file()
    assert not config.LLM_API_KEY
    return config.DATABASE_URL


@pytest.fixture(scope="session")
def client(isolated):
    from app.main import app
    from fastapi.testclient import TestClient

    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture(scope="session")
def sql(isolated):
    import asyncio

    import asyncpg

    async def query(statement, params):
        db = await asyncpg.connect(isolated)
        try:
            return await db.fetch(statement, *params)
        finally:
            await db.close()

    return lambda statement, *args: asyncio.run(query(statement, args))


@pytest.fixture(scope="session")
def label():
    return (ROOT / "data/label.png").read_bytes()


def pytest_make_parametrize_id(config, val, argname):
    if isinstance(val, str):
        return val
    if isinstance(val, bytes):
        return {
            b"GIF89a": "GIF",
            b"": "empty",
            b"\xff\xd8\xff": "JPEG",
            bytes.fromhex("89504e470d0a1a0a"): "PNG",
        }.get(val)


collect_ignore = ["legacy"]
