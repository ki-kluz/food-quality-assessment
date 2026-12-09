import json

import psycopg
import pytest
from fastapi.testclient import TestClient

from foodqa.api.admin import MAX_BODY, parse_admin_ids
from foodqa.infrastructure.seed import seed_demo
from foodqa.main import create_app
from test_history import HISTORY, MIGRATIONS, RAW, SCAN, TOKEN, headers, history_database


CATALOG = "/api/v1/admin/catalog"
IMPORT = CATALOG + "/import"
RULES = "/api/v1/admin/rules"
APPLIED = {"message": "Изменения применены"}


def row(id="sample", name="Е-150а", *, weight=100):
    return {"id": id, "name": name, "base_penalty": 10, "is_e_additive": True,
            "categories": [{"name": "Тестовая", "weight": weight}]}


@pytest.fixture
def admin(history_database):
    with psycopg.connect(history_database) as db:
        db.execute((MIGRATIONS / "003_admin_catalog.sql").read_text())
    seed_demo(history_database)
    app = create_app(history_database, auth_mode="telegram", bot_token=TOKEN,
                     admin_ids=frozenset({42}))
    with TestClient(app) as client:
        yield client


def read(admin):
    resp = admin.get(CATALOG, headers=headers(42))
    assert resp.status_code == 200
    assert resp.headers["cache-control"] == "no-store"
    return resp.json()


def upload(admin, text):
    return admin.post(IMPORT, content=text, headers={**headers(42), "Content-Type": "application/json"})


def test_access_precedes_body_parsing(admin):
    for method, route in [("GET", CATALOG), ("POST", IMPORT), ("PUT", RULES)]:
        for who, status in [({}, 401), (headers(43), 403)]:
            resp = admin.request(method, route, headers=who, content=b"bad")
            assert resp.status_code == status
            assert resp.headers["cache-control"] == "no-store"
    assert TestClient(create_app()).get(CATALOG, headers=headers(42)).status_code == 401
    assert parse_admin_ids("42, 43") == {42,43}
    assert not parse_admin_ids(None)
    for bad in ("0", "1,,2", "all", "42,foo", "-2", str(2**52)):
        with pytest.raises(ValueError):
            parse_admin_ids(bad)


def test_import_preserves_history_and_shared_rules(admin):
    check = admin.post(SCAN, json={"text": RAW}, headers=headers(43))
    assert check.json()["score"] == 87
    old = admin.get(HISTORY, headers=headers(43)).json()["items"][0]
    payload = [row(), row("other", "другой ингредиент")]
    for _ in range(2):
        assert admin.post(IMPORT, json=payload, headers=headers(42)).json() == APPLIED
    state = read(admin)
    assert len(state["ingredients"]) == 5
    sample = next(i for i in state["ingredients"] if i["id"] == "sample")
    assert sample == {"id":"sample", "name":"Е-150а", "is_e_additive":True,
                      "base_penalty":10, "categories":["Тестовая"]}
    assert admin.post(SCAN, headers=headers(43), json={"text": "e150a"}).json()["score"] == 90
    payload[0]["categories"] = [{"name":"Тестовая 2", "weight":0}]
    assert admin.post(IMPORT, json=payload[:1], headers=headers(42)).json() == APPLIED
    assert admin.post(SCAN, headers=headers(43), json={"text":"Е150а"}).json()["score"] == 100
    changed = {"ingredients":[{"id":"b", "base_penalty":100, "categories":["Категория А"]}],
               "categories":[{"name":"Категория А", "weight":0}]}
    assert admin.put(RULES, json=changed, headers=headers(42)).json() == APPLIED
    assert admin.post(SCAN, json={"text": RAW}, headers=headers(43)).json()["score"] == 100
    assert admin.get(HISTORY + "/" + old["id"], headers=headers(43)).json()["score"] == 87


def test_import_atomic_and_line_numbers(admin):
    state = read(admin)
    first = row()
    for invalid in [
        row("b", "эталон а"), row("sample", "новое имя"), row("second", "e150a"),
        row("second", "новое имя", weight=30), dict(row(), status="pending"),
        dict(row(), base_penalty=True), dict(row(), base_penalty="10"),
        dict(row(), is_e_additive=1), dict(row(), categories=[]), dict(row(), base_penalty=101),
    ]:
        # A line may start with an object, regardless of indentation.
        source = "[\n" + json.dumps(first) + ",\n\n " + json.dumps(invalid) + "\n]"
        resp = upload(admin, source)
        assert resp.status_code == 422
        assert resp.json()["error"] == {"code":"INVALID_CATALOG","message":"Неверная структура файла","line":4}
        assert read(admin) == state
    number_field = '"base_penalty": 10'
    for value in ("1e-100000000", "99.999999999999999999", "NaN", "Infinity"):
        invalid = json.dumps(row()).replace(number_field, '"base_penalty": ' + value)
        assert upload(admin, "[\n" + invalid + "]").json()["error"]["line"] == 2
    duplicate = json.dumps(row()).replace(number_field, number_field + ", " + number_field)
    assert upload(admin, "[\n" + duplicate + "]").json()["error"]["line"] == 2
    assert read(admin) == state
    bad_syntax = upload(admin, '[\n  {"id":\n}\n]')
    assert bad_syntax.json()["error"]["line"] == 3
    assert upload(admin, b"[\n\xff]").json()["error"]["line"] == 2
    assert upload(admin, " " * (MAX_BODY + 1)).status_code == 413


def test_rules_rollback_and_strict_values(admin):
    original = read(admin)
    valid_category = [{"name": "Категория А", "weight": 0}]
    for change in [
        {"id":"missing","base_penalty":10,"categories":["Категория А"]},
        {"id":"a","base_penalty":100,"categories":["несуществующая"]},
        {"id":"a","base_penalty":False,"categories":["Категория А"]},
        {"id":"a","base_penalty":-1,"categories":["Категория А"]},
    ]:
        resp = admin.put(RULES, json={"categories":valid_category,"ingredients":[change]}, headers=headers(42))
        assert resp.status_code == 422
        assert resp.json()["error"]["code"] == "INVALID_RULES"
        assert read(admin) == original


def test_migration_backfills_legacy_names_and_additives(history_database):
    with psycopg.connect(history_database) as db:
        db.execute("""INSERT INTO ingredient (id, normalized_name, base_penalty)
                      VALUES ('legacy-additive', 'e150a', 0)""")
        db.execute((MIGRATIONS / "003_admin_catalog.sql").read_text())
        assert db.execute("""SELECT display_name,is_e_additive FROM ingredient
                             WHERE id IN ('a','legacy-additive') ORDER BY id""").fetchall() == [
            ("эталон а", False), ("e150a", True),
        ]
    seed_demo(history_database)


def test_cannot_reassign_existing_name_to_another_id_in_either_order(admin):
    original = read(admin)
    rename = row("a", "новое название")
    transfer = row("b", "эталон а")
    for entries, line in (([rename, transfer], 3), ([transfer, rename], 2)):
        response = upload(admin, "[\n" + ",\n".join(map(json.dumps, entries)) + "\n]")
        assert response.status_code == 422
        assert response.json()["error"]["line"] == line
        assert read(admin) == original
