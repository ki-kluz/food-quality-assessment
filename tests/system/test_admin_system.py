"""Сквозные сценарии FoodQA с разными ролями и PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor

from support import API, HISTORY, TEXT, scan, user, users

ADMIN = API + "admin/"
ROOT = user(42)


def test_admin_system_parallel_access(client):
    """После блокировки уже зарегистрированные пользователи теряют доступ."""
    ids = [next(users) for _ in range(6)]
    for uid in ids:
        assert client.get(API + "me", headers=user(uid)).is_success

    def restrict(uid, blocked):
        response = client.put(ADMIN + f"users/{uid}", headers=ROOT, json={"blocked": blocked})
        assert response.is_success

    def evaluate(uid):
        return client.post(TEXT, json={"text": "молоко, сахар"}, headers=user(uid)).status_code

    def totals():
        period = client.get(ADMIN + "stats", headers=ROOT).json()[-1]
        return period["total"], period["users"]

    count, people = totals()
    try:
        for uid in ids[::2]:
            restrict(uid, True)
        with ThreadPoolExecutor(max_workers=6) as pool:
            assert list(pool.map(evaluate, ids)) == [403, 200] * 3
        assert totals() == (count + 3, people + 3)
    finally:
        for uid in ids[::2]:
            restrict(uid, False)
    with ThreadPoolExecutor(max_workers=6) as pool:
        assert list(pool.map(evaluate, ids)) == [200] * 6
    assert totals() == (count + 9, people + 6)


def test_admin_system_catalog_lifecycle(client, uid):
    """Импорт, поиск по синониму, изменение веса, архивация и история."""
    def save(route, body):
        response = client.post(ADMIN + route, headers=ROOT, json=body)
        assert response.is_success, response.text
        return response.json()

    name, alias = "сироп учебный", "сироп контрольный"
    save("ingredients", [{"name": name, "aliases": [alias], "category": "категория стенда",
                          "penalty": 20, "is_additive": False}])
    catalog = client.get(ADMIN + "catalog", headers=ROOT).json()
    item = next(x for x in catalog["items"] if x["n"] == name)
    category = next(c for c in catalog["categories"] if c["id"] in item["cats"])
    first = scan(client, uid, alias)
    assert first["score"] == 80
    save("category", dict(category, w=25))
    second = scan(client, uid, name)
    assert second["score"] == 95
    save("remove", [item["id"]])
    assert not any(x["id"] == item["id"] for x in client.get(ADMIN + "catalog", headers=ROOT).json()["items"])
    for text in (name, alias):
        response = client.post(API + "scans/preview", headers=user(uid), json={"text": text})
        assert response.json()["flagged"] == []
    for saved in (first, second):
        endpoint = HISTORY + "/" + str(saved["id"])
        assert client.get(endpoint, headers=user(uid)).json() == saved
        assert client.get(endpoint, headers=ROOT).status_code == 404
