import pytest
from support import API, HISTORY, TEXT, scan, user

ADMIN = API + "admin/"
ROOT = user(42)


def test_user_access(client, uid):
    assert client.get(API + "me", headers=user(uid)).json() == {"admin": False}
    for path in ["users", "stats", "catalog"]:
        assert client.get(ADMIN + path).status_code == 401
        assert client.get(ADMIN + path, headers=user(uid)).status_code == 403
    rows = client.get(ADMIN + "users", headers=ROOT).json()
    assert all(set(r) == {"id","admin","me","blocked","can_manage_role"} for r in rows)
    assert any(r["id"] == str(uid) and r["can_manage_role"] is True for r in rows)
    assert any(r["me"] and r["can_manage_role"] is False for r in rows)
    assert client.put(ADMIN+"users/42", headers=ROOT, json={"blocked":True}).status_code == 403
    for blocked in (True,False):
        assert client.put(ADMIN+f"users/{uid}",headers=ROOT,json={"blocked":blocked}).is_success
        assert client.get(HISTORY,headers=user(uid)).status_code == (403 if blocked else 200)
        if blocked:
            assert client.post(TEXT,headers=user(uid),json={"text":"молоко"}).status_code == 403


def test_catalog_panel(client, uid):
    def save(path, data):
        response = client.post(ADMIN+path, headers=ROOT, json=data)
        assert response.is_success, response.text
        return response.json()

    def stats():
        return client.get(ADMIN+"stats",headers=ROOT).json()

    cats = [save("category", {"n":n,"w":w}) for n,w in [("пример первый",100),("пример второй",30)]]
    x = save("ingredient", {"n":"мармелад учебный","p":10,"cats":[c["id"] for c in cats],
                            "aliases":["мармелад пробный"]})
    before = stats()
    old = scan(client, uid, "мармелад пробный")
    assert old["score"] == 90
    for a,b in zip(before,stats(),strict=True):
        assert b["total"] == a["total"] + 1 == sum(b["values"])
        assert b["users"] == a["users"] + 1
    save("category",dict(cats[0],w=50))
    assert scan(client,uid,x["n"])["score"] == 95
    save("ingredient",dict(x,p=20,aliases=[]))
    assert scan(client,uid,x["n"])["score"] == 90
    assert client.post(ADMIN+"ingredient",headers=ROOT,json=dict(x,p=101)).status_code == 422
    save("remove",[x["id"]])
    assert x["id"] not in [r["id"] for r in client.get(ADMIN+"catalog",headers=ROOT).json()["items"]]
    history = HISTORY + "/" + str(old["id"])
    assert client.get(history,headers=ROOT).status_code == 404
    assert client.get(history,headers=user(uid)).json() == old


@pytest.mark.srs("FR-088")
@pytest.mark.parametrize("method,path,body", [
    ("POST", "category", {"n": "недоступная категория", "w": 80}),
    ("POST", "ingredient", {"n": "недоступный ингредиент", "p": 5, "cats": [1]}),
    ("POST", "remove", [1]),
    ("PUT", "users/{target}", {"blocked": True}),
])
def test_admin_writes_require_role(client, uid, method, path, body):
    endpoint = ADMIN + path.format(target=uid)
    if method == "PUT":
        assert client.get(API + "me", headers=user(uid)).is_success
    assert client.request(method, endpoint, json=body).status_code == 401
    assert client.request(method, endpoint, headers=user(uid), json=body).status_code == 403


def test_admin_failed_edit_preserves_ingredient(client):
    def get_item():
        rows = client.get(ADMIN + "catalog", headers=ROOT).json()["items"]
        return next(x for x in rows if x["n"] == "e211")

    original = get_item()
    invalid = dict(original, p=99, cats=[*original["cats"], -1], aliases=[])
    response = client.post(ADMIN + "ingredient", headers=ROOT, json=invalid)
    assert response.status_code == 422
    assert get_item() == original


def test_admin_block_preserves_private_history(client, uid):
    owner = user(uid)
    saved = scan(client, uid)
    path = HISTORY + "/" + str(saved["id"])
    access = ADMIN + f"users/{uid}"
    assert client.put(access, headers=ROOT, json={"blocked": True}).is_success
    try:
        assert client.delete(HISTORY, headers=owner).status_code == 403
        # Удаление чужой записи не раскрывает её существование.
        assert client.delete(path, headers=ROOT).json() == {"ok": True}
        assert client.get(path, headers=ROOT).status_code == 404
    finally:
        assert client.put(access, headers=ROOT, json={"blocked": False}).is_success
    assert client.get(path, headers=owner).json() == saved


def test_admin_stats_count_people_once_per_period(client, uid, sql):
    def periods():
        response = client.get(ADMIN + "stats", headers=ROOT)
        assert response.is_success
        return [(p["total"], p["users"]) for p in response.json()]

    before = periods()
    for days in (0, 0, 7, 45):
        result = scan(client, uid, "молоко, сахар")
        sql("UPDATE assessment SET created_at=now()-make_interval(days => $1) WHERE id=$2",
            days, result["id"])
    assert periods() == [(total + added, users + 1)
                         for (total, users), added in zip(before, (2, 3, 4), strict=True)]
