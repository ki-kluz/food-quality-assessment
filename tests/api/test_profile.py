import pytest
from support import API, history, scan, user, users

PROFILE = API + "profile"
EMPTY = dict(allergens=[], restrictions=[], unwanted=[])


def read(client, uid):
    r = client.get(PROFILE, headers=user(uid))
    assert r.is_success, r.text
    return r.json()


def selection(client, uid, name="e211"):
    data = read(client, uid)
    return {group: [next(x["id"] for x in data[group] if x["name"] == label)]
            for group, label in zip(EMPTY, ["Молоко", "Лактоза", name])}


def save(client, uid, data):
    r = client.put(PROFILE, headers=user(uid), json=data)
    assert r.is_success, r.text
    return r.json()


def test_preferences(client, uid):
    assert client.get(PROFILE).status_code == 401
    assert read(client, uid)["selected"] == EMPTY
    original = selection(client, uid)
    for _ in range(2):
        assert save(client, uid, {k: v * 2 for k, v in original.items()}) == original
    assert read(client, uid)["selected"] == original
    other = next(users)
    assert read(client, other)["selected"] == EMPTY
    assert client.put(PROFILE, headers=user(other), json=dict(EMPTY, uid=uid)).status_code == 422
    reset = dict(original, restrictions=[])
    save(client, uid, reset)
    assert read(client, uid)["selected"] == reset
    assert save(client, uid, EMPTY) == EMPTY


@pytest.mark.parametrize("invalid", [-1, True, "1", 0, 2**63, 987654321])
def test_invalid_selection(client, uid, invalid):
    body = dict(EMPTY, unwanted=[invalid])
    assert client.put(PROFILE, headers=user(uid), json=body).status_code == 422
    assert read(client, uid)["selected"] == EMPTY


def test_preferences_rollback(client, uid, sql):
    original = save(client, uid, selection(client, uid))
    scan(client, uid)
    sql(f"""CREATE FUNCTION fail_save() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'rollback'; END $$""")
    sql(f"""CREATE TRIGGER fail_save BEFORE DELETE ON user_restrictions
            FOR EACH ROW WHEN (OLD.user_id={uid}) EXECUTE FUNCTION fail_save()""")
    try:
        assert client.put(PROFILE, headers=user(uid), json=EMPTY).status_code == 500
        assert read(client, uid)["selected"] == original
        assert len(history(client, uid)) == 1
    finally:
        sql("DROP TRIGGER fail_save ON user_restrictions")
        sql("DROP FUNCTION fail_save()")


def test_personal_matches(client, uid):
    text = "молоко, молоко, смесь (Е-211, бензоат натрия), абракадабра"
    first = scan(client, uid, text)
    assert first["unknown"] and first["id"]
    aid = first["id"]
    path = API + f"scans/{aid}/matches"

    def check():
        return client.get(path, headers=user(uid)).json()

    assert check() == {"state": "empty"}
    milk = selection(client, uid, "молоко")
    for n in range(1, 4):
        save(client, uid, {**EMPTY, **dict(list(milk.items())[:n])})
        item, = check()["matches"]
        assert len(item["reasons"]) == n and item["name"] == "молоко"
    save(client, uid, selection(client, uid))
    result = check()
    assert [x["name"] for x in result["matches"]] == ["молоко", "e211"]
    assert client.get(path, headers=user(42)).status_code == 404
    for owner, expected in [(uid, {str(aid): result}), (42, {})]:
        assert client.post(API + "history/matches", headers=user(owner), json=[aid]).json() == expected
    assert len(history(client, uid)) == 1
    second = scan(client, uid, text)
    for key in set(first) - {"id", "ts"}:
        assert first[key] == second[key]
    save(client, uid, dict(EMPTY, unwanted=selection(client, uid, "соль")["unwanted"]))
    assert check() == {"state": "checked", "matches": []}
    assert scan(client, uid, "абракадабра")["id"] is None
    assert len(history(client, uid)) == 2


def test_admin_features(client, uid):
    path = API + "admin/ingredient"
    root = user(42)
    prefs = selection(client, uid)
    save(client, uid, prefs)
    body = dict(n="сироп малиновый тестовый", aliases=["сироп проверочный"], p=8, cats=[1])
    item = client.post(path, headers=root, json=body).json()
    old = scan(client, uid, body["aliases"][0])
    match = API + f"scans/{old['id']}/matches"
    assert not client.get(match, headers=user(uid)).json()["matches"]
    new = dict(item, allergens=prefs["allergens"], restrictions=prefs["restrictions"])
    assert client.post(path, headers=user(uid), json=new).status_code == 403
    assert client.post(path, headers=root, json=new).is_success
    assert client.post(path, headers=root, json=item).is_success
    invalid = dict(new, allergens=[], restrictions=[999999], p=89)
    assert client.post(path, headers=root, json=invalid).status_code == 422
    assert len(client.get(match, headers=user(uid)).json()["matches"][0]["reasons"]) == 2
    assert scan(client, uid, body["aliases"][0])["score"] == old["score"]
    iid = item["id"]
    save(client, uid, dict(EMPTY, unwanted=[iid]))
    assert client.post(API + "admin/remove", headers=root, json=[iid]).is_success
    assert client.get(match, headers=user(uid)).json()["matches"]
    assert any(r["id"] == iid and r["archived"] for r in read(client, uid)["unwanted"])
    save(client, uid, EMPTY)
    assert client.put(PROFILE, headers=user(uid), json=dict(EMPTY, unwanted=[iid])).status_code == 422


def test_explanation_without_preferences(client, uid, monkeypatch):
    from app import llm

    save(client, uid, selection(client, uid))
    scan_result = scan(client, uid)
    sent = []

    async def explain(payload):
        sent.append(payload)
        return "Пояснение"

    monkeypatch.setattr(llm, "explain", explain)
    path = API + f"scans/{scan_result['id']}/"
    assert client.get(path + "matches", headers=user(uid)).json()["matches"]
    for _ in range(2):
        assert client.post(path + "explain", headers=user(uid)).is_success
    assert sent == [scan_result]
    assert len(history(client, uid)) == 1


def test_profile_signed_identity(client, uid, sql):
    import hashlib
    import hmac
    import json
    import time
    from urllib.parse import urlencode

    from app import auth

    person = {"first_name": "Анна", "username": "test", "photo_url": "https://example.org/photo"}
    fields = {"auth_date": str(int(time.time())), "user": json.dumps(dict(person, id=uid))}
    key = hmac.digest(b"WebAppData", auth.BOT_TOKEN.encode(), hashlib.sha256)
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    fields["hash"] = hmac.digest(key, check.encode(), hashlib.sha256).hex()
    header = {"X-Telegram-Init-Data": urlencode(fields)}
    assert client.get(PROFILE, headers=header).json()["user"] == person
    assert dict(sql("SELECT * FROM users WHERE telegram_id=$1", uid)[0]) == {"telegram_id": uid}
    header["X-Telegram-Init-Data"] += "1"
    assert client.get(PROFILE, headers=header).status_code == 401
