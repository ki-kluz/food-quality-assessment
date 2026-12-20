import os
import time
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

from foodqa.infrastructure.seed import seed_demo
from foodqa.main import create_app

from test_telegram_auth import HEADER, TOKEN, signed_data


HISTORY = "/api/v1/history"
SCAN = "/api/v1/scans/text"
MIGRATIONS = Path(__file__).resolve().parents[3] / "database/migrations"
RAW = " Состав: ЭТАЛОН А, эталон а, ЭТАЛОН Б. "


def headers(user_id):
    return {HEADER: signed_data(int(time.time()), f'{{"id":{user_id},"first_name":"Тест"}}')}


@pytest.fixture
def history_database():
    dsn = os.environ.get("FOODQA_TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("Set FOODQA_TEST_DATABASE_URL to a local PostgreSQL test database")
    schema = "test_history_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            scoped_dsn = make_conninfo(dsn, options=f"-c search_path={schema}")
            with psycopg.connect(scoped_dsn) as migration:
                migration.execute((MIGRATIONS / "001_ingredient_catalog.sql").read_text())
            seed_demo(scoped_dsn)
            with psycopg.connect(scoped_dsn) as migration:
                migration.execute((MIGRATIONS / "002_assessment_history.sql").read_text())
            yield scoped_dsn
        finally:
            connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


@pytest.fixture
def history_client(history_database):
    with TestClient(create_app(history_database, auth_mode="telegram", bot_token=TOKEN)) as client:
        yield client


def scan(client, user, text=RAW):
    response = client.post(SCAN, json={"text": text}, headers=headers(user))
    assert response.status_code == 200
    return response.json()


def test_no_anonymous_history_in_demo():
    client = TestClient(create_app())
    assert client.post(SCAN, json={"text": RAW}).status_code == 200
    for method, path in (("get", HISTORY), ("get", HISTORY + "/1"),
                         ("delete", HISTORY + "/1"), ("delete", HISTORY)):
        assert client.request(method, path).status_code == 401


def test_snapshot_exactly_once_and_preserves_original_result(history_client, history_database):
    client = history_client
    assert scan(client, 42) == {
        "score": 87, "ingredients": ["эталон а", "эталон а", "эталон б"],
        "unknown_ingredients": [], "partial_match": False,
        "reasons": [
            {"ingredient": "эталон а", "category": "Категория А", "penalty": 8},
            {"ingredient": "эталон б", "category": "Категория Б", "penalty": 5},
        ],
    }
    for text in ("", "Состав: я", "неизвестный компонент", "эталон а\x00"):
        response = client.post(SCAN, json={"text": text}, headers=headers(42))
        assert response.status_code == 422
    page = client.get(HISTORY, headers=headers(42)).json()
    assert len(page["items"]) == 1
    entry = page["items"][0]
    assert entry["score"] == 87
    assert entry["ingredients"] == ["эталон а", "эталон а", "эталон б"]
    path = HISTORY + "/" + entry["id"]
    assert client.get(path, headers=headers(42)).json() == {**entry, "raw_input": RAW}
    with psycopg.connect(history_database) as connection:
        assert connection.execute("SELECT telegram_user_id, raw_input FROM assessment").fetchall() == [(42, RAW)]
        connection.execute("UPDATE ingredient SET base_penalty = 0 WHERE id = 'a'")
    assert scan(client, 42)["score"] == 95
    assert client.get(path, headers=headers(42)).json()["score"] == 87


def test_commit_failure_rolls_back_scan(history_client, history_database):
    with psycopg.connect(history_database) as connection:
        connection.execute("""
            CREATE FUNCTION reject_assessment() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'Synthetic failure at commit';
            END;
            $$;
            CREATE CONSTRAINT TRIGGER reject_assessment_on_commit
            AFTER INSERT ON assessment DEFERRABLE INITIALLY DEFERRED
            FOR EACH ROW EXECUTE FUNCTION reject_assessment();
        """)
    response = history_client.post(SCAN, json={"text": RAW}, headers=headers(42))
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "STORAGE_UNAVAILABLE"
    with psycopg.connect(history_database) as connection:
        assert connection.execute("SELECT count(*) FROM assessment").fetchone()[0] == 0


def test_paging_ties_and_owner_isolation(history_client, history_database):
    client = history_client
    for _ in range(12):
        scan(client, 42)
    scan(client, 43)
    with psycopg.connect(history_database) as connection:
        connection.execute("UPDATE assessment SET created_at = '2026-01-01T00:00:00Z'")
        expected = connection.execute(
            "SELECT id::text FROM assessment WHERE telegram_user_id = 42 ORDER BY assessment.id DESC"
        ).fetchall()
    items = []
    cursor = {}
    for count in (5, 10, 12):
        response = client.get(HISTORY, headers=headers(42), params=cursor)
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        data = response.json()
        items.extend(data["items"])
        assert len(items) == count
        cursor = data["next_cursor"]
    assert cursor is None
    ids = [item["id"] for item in items]
    assert ids == [row[0] for row in expected]

    first_path = HISTORY + "/" + ids[0]
    other = client.get(HISTORY, headers=headers(43)).json()["items"]
    assert len(other) == 1 and other[0]["id"] not in ids
    for method, path in (("GET", HISTORY), ("GET", first_path),
                         ("DELETE", first_path), ("DELETE", HISTORY)):
        assert client.request(method, path).status_code == 401
        assert client.request(method, path, headers={HEADER: "invalid"}).status_code == 401
    assert client.get(first_path, headers=headers(43)).status_code == 404
    assert client.delete(first_path, headers=headers(43)).status_code == 404
    assert client.delete(first_path, headers=headers(42)).status_code == 204
    assert client.get(first_path, headers=headers(42)).status_code == 404
    assert len(client.get(HISTORY, headers=headers(42)).json()["items"]) == 5
    assert client.delete(HISTORY, headers=headers(42)).status_code == 204
    assert client.get(HISTORY, headers=headers(42)).json() == {"items": [], "next_cursor": None}
    assert client.get(HISTORY, headers=headers(43)).json()["items"] == other


@pytest.mark.parametrize("path", [HISTORY + "/abc", HISTORY + "?before_time=bad&before_id=1"])
def test_invalid_history_parameter_returns_field_validation_error(history_client, path):
    response = history_client.get(path, headers=headers(42))
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail[0]["loc"][-1] in {"entry_id", "before_time"}
