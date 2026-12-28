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
