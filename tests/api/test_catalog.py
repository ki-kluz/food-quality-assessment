import pytest
from support import HISTORY, IMPORT, WEIGHT, entry, scan, srs, user


def send(client, records):
    return client.post(IMPORT, json=records, headers=user(42))


def change(client, name, weight):
    return client.put(WEIGHT + name, headers=user(42), json={"weight": weight})


@srs("FR-090", "FR-093", "FR-099", "NFR-026")
def test_import_repeated(client, sql):
    data = [entry(f"контроль {n}", n) for n in range(10)]
    for _ in range(2):
        r = send(client, data)
        assert r.status_code == 200
        assert r.json() == {"message": "Изменения применены", "count": 10}
    rows = sql("SELECT name,base_penalty FROM ingredient WHERE name LIKE 'контроль %' ORDER BY name")
    assert [tuple(x) for x in rows] == [(d["name"], d["penalty"]) for d in data]


@srs("FR-091", "FR-092")
@pytest.mark.parametrize("key", ["name", "category", "penalty", "is_additive"])
def test_required_fields(client, sql, key):
    bad = entry("неполный", 1)
    del bad[key]
    name = "откат " + key
    r = send(client, [entry(name, 10), bad])
    assert r.status_code == 422, r.text
    assert "строка 2" in r.json()["detail"]
    assert not sql("SELECT id FROM ingredient WHERE name=$1", name)


@srs("FR-092", "FR-096")
@pytest.mark.parametrize("value", [-1, -0.01, 100.01, 101])
def test_reject_penalty(client, sql, value):
    r = send(client, [entry("атомарный", 1), entry("нарушение", value)])
    assert r.status_code == 422 and "строка 2" in r.json()["detail"]
    assert not sql("SELECT 1 FROM ingredient WHERE name='атомарный'")


@srs("FR-093", "FR-096", "NFR-026")
@pytest.mark.parametrize("value", [0, 0.125, 50, 99.99, 100])
def test_penalty(client, sql, value):
    assert send(client, [entry("допустимый", value)]).status_code == 200
    assert sql("SELECT base_penalty FROM ingredient WHERE name='допустимый'")[0][0] == value


@srs("FR-096", "FR-097", "FR-099")
@pytest.mark.parametrize("weight", [-1, -0.01, 0, 0.5, 50, 99.99, 100, 100.01, 101])
def test_weight(client, sql, weight):
    name = "изменяемый"
    assert send(client, [entry(name, 10)]).status_code == 200
    query = "SELECT weight FROM ingredient_category WHERE name=$1"
    previous = sql(query, name)[0][0]
    valid = 0 <= weight <= 100
    r = change(client, name, weight)
    assert r.status_code == (200 if valid else 422)
    if valid:
        assert r.json()["message"] == "Изменения применены"
    assert sql(query, name)[0][0] == (weight if valid else previous)


@srs("FR-098", "NFR-026")
def test_snapshot(client, uid):
    name = "сменавеса"
    assert send(client, [entry(name, 10)]).status_code == 200
    assert change(client, name, 100).status_code == 200
    before = scan(client, uid, name)
    assert change(client, name, 0).status_code == 200
    after = scan(client, uid, name)
    assert before["score"] < after["score"] == 100
    assert client.get(HISTORY + "/" + str(before["id"]), headers=user(uid)).json() == before


@srs("FR-091", "FR-092")
@pytest.mark.parametrize("field,value", [
    ("name", " "), ("category", ""), ("is_additive", "false"), ("is_additive", 1),
    ("penalty", True), ("penalty", "8"), ("aliases", "соль"), ("aliases", [None]),
])
def test_invalid_field_types(client, sql, field, value):
    row = entry("новый компонент", 5)
    row[field] = value
    assert send(client, [entry("откат партии", 7), row]).status_code == 422
    assert not sql("SELECT id FROM ingredient WHERE name='откат партии'")


@srs("FR-096", "FR-097")
def test_missing_category(client):
    assert change(client, "несуществующая категория", 80).status_code == 404
