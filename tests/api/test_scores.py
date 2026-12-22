"""Проверки SD §4. Эталонные числа заданы до запроса к серверу."""

import pytest
from support import IMPORT, WEIGHT, M, X, entry, scan, srs, user

A, B, C, D = "пример альфа", "пример бета", "пример гамма", "пример дельта"
ALIAS = "синоним альфа"


@pytest.fixture(scope="module")
def refs(client):
    records = [entry(A, 10, aliases=[ALIAS]), entry(B, 20), entry(C, 5), entry(D, 100)]
    r = client.post(IMPORT, headers=user(42), json=records)
    assert r.status_code == 200, r.text
    for name, weight in [(A, 80), (B, 50), (C, 50), (D, 100)]:
        assert client.put(WEIGHT + name, headers=user(42), json={"weight": weight}).status_code == 200


@srs("FR-060", "FR-063", "BR-002")
@pytest.mark.parametrize(
    "names,score,charges",
    [
        ([A], 92, [8]),
        ([B], 90, [10]),
        ([C], 98, [2.5]),
        ([D], 0, [100]),
        ([A, X, B], 87, [8, 5]),
        ([A, B, A], 85, [8, 7.5]),
        ([A, ALIAS], 92, [8]),
        ([A, B, C], 83, [8, 7.5, 1.25]),
        ([A, B, D], 35, [8, 7.5, 50]),
        ([D, B], 0, [100, 5]),
        ([X, A, A, A], 93, [20 / 3]),
        ([A, C, B], 85, [8, 1.875, 5]),
    ],
    ids=[
        "single-A",
        "single-B",
        "half-up",
        "lower-bound",
        "unknown-between",
        "duplicate-end",
        "alias",
        "no-intermediate-round",
        "third-position",
        "clamp",
        "fraction",
        "unequal-order",
    ],
)
def test_effective_penalty(client, refs, uid, names, score, charges):
    r = scan(client, uid, ", ".join(names))
    assert r["rated"] and r["ingredients"] == names
    assert r["score"] == score
    assert [x["pen"] for x in r["negatives"]] == pytest.approx(sorted(charges, reverse=True))


@srs("FR-059", "NFR-022")
@pytest.mark.parametrize("first,second", [("сахар", "сахар"), ("соль", "соль"), (A, ALIAS), (ALIAS, A)])
def test_first_id_only(client, refs, uid, first, second):
    single = scan(client, uid, first + ", молоко")
    dup = scan(client, uid, ", ".join([first, second, "молоко"]))
    assert single["score"] == dup["score"]
    assert len(dup["negatives"]) == 1
    assert dup["negatives"] == single["negatives"]


@srs("FR-063", "NFR-022")
@pytest.mark.parametrize(
    "text", [M, "молоко", "какао, сахар, соль", "вода, соль", "молоко, " + X + ", соль"]
)
def test_repeat(client, uid, text):
    first, second = [scan(client, uid, text) for _ in range(2)]
    assert first["rated"] and type(first["score"]) is int and 0 <= first["score"] <= 100
    for field in ("score", "ingredients", "negatives", "unknown"):
        assert first[field] == second[field]


@srs("FR-050", "FR-060", "FR-066")
@pytest.mark.parametrize("extra", [20, 50, 80])
def test_multiple_categories(client, sql, uid, extra):
    name = "многокатегорийный"
    assert client.post(IMPORT, headers=user(42), json=[entry(name, 20)]).status_code == 200
    assert client.put(WEIGHT + name, headers=user(42), json={"weight": 50}).status_code == 200
    sql(
        "INSERT INTO ingredient_category(name,weight) VALUES ('запасная',$1) "
        "ON CONFLICT(name) DO UPDATE SET weight=$1",
        extra,
    )
    sql(
        "INSERT INTO ingredient_category_link SELECT i.id,c.id FROM ingredient i,ingredient_category c "
        "WHERE i.name=$1 AND c.name='запасная'",
        name,
    )
    r = scan(client, uid, name)
    assert len(r["negatives"]) == 1
    reason = r["negatives"][0]
    assert set(reason["category"].split(", ")) == {name, "запасная"}
    assert reason["pen"] == (16 if extra == 80 else 10)


@srs("UI-036", "FR-060")
def test_rule_units(client, refs, uid):
    items = client.get("/api/v1/rules", headers=user(uid)).json()["items"]
    assert next(row for row in items if row["category"] == A) == {
        "category": A, "min": 10, "max": 10, "weight": 80,
    }
