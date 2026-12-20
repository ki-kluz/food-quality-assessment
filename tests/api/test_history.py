import pytest
from support import HISTORY, TEXT, M, history, scan, srs, user, users


@srs("FR-076", "FR-077", "FR-079")
@pytest.mark.parametrize("values", [[M], ["соль", "сахар"], [M, M, M]])
def test_recent_first(client, uid, values):
    created = [scan(client, uid, v) for v in values]
    items = history(client, uid)
    assert [(i["id"], i["list"], i["score"], i["ts"]) for i in items] == [
        (x["id"], x["full"], x["score"], x["ts"]) for x in reversed(created)
    ]


@srs("FR-039", "FR-077")
@pytest.mark.parametrize("text", ["  МОЛОКО, Сахар,  соль.", "Состав: вода; соль. ГОСТ 1"])
def test_exact_input(client, uid, text, sql):
    record = scan(client, uid, text)
    saved = sql("SELECT * FROM assessment WHERE id=$1", record["id"])[0]
    assert text == saved["raw_input"], "В записи assessment отсутствует исходная строка"


@srs("NFR-015")
@pytest.mark.parametrize("method", ["GET", "DELETE", "POST"])
@pytest.mark.parametrize("other", [42, 43])
def test_isolation(client, uid, method, other):
    item = scan(client, uid)
    path = HISTORY + "/" + str(item["id"])
    url = path if method != "POST" else f"/api/v1/scans/{item['id']}/explain"
    r = client.request(method, url, headers=user(other))
    assert r.status_code in ({200, 403, 404} if method == "DELETE" else {403, 404})
    assert "ingredients" not in r.json()
    assert client.get(path, headers=user(uid)).json() == item


@srs("FR-083", "NFR-016")
def test_delete_one(client, uid):
    ids = [scan(client, uid)["id"] for _ in range(11)]
    path = HISTORY + "/" + str(ids[-1])
    assert client.delete(path, headers=user(uid)).status_code == 200
    assert {x["id"] for x in history(client, uid)} == set(ids[:-1])
    assert client.get(path, headers=user(uid)).status_code == 404


@srs("FR-085", "NFR-015", "NFR-016")
def test_clear_only_own(client, uid):
    other = next(users)
    keep = scan(client, other)
    for _ in range(3):
        scan(client, uid)
    assert client.delete(HISTORY, headers=user(uid)).status_code == 200
    assert not history(client, uid)
    assert [x["id"] for x in history(client, other)] == [keep["id"]]


@srs("FR-078", "FR-079", "BR-005")
@pytest.mark.parametrize("count", [5, 6, 12, 51])
def test_pages(client, uid, count, sql):
    ids = [scan(client, uid)["id"] for _ in range(count)]
    if count == 12:
        sql("UPDATE assessment SET created_at='2026-12-17 12:00:00+03' WHERE user_id=$1", uid)
    pages = [history(client, uid, limit=5, offset=i) for i in range(0, count + 1, 5)]
    assert [len(p) for p in pages] == [min(5, count - i) for i in range(0, count + 1, 5)]
    assert sorted(x["id"] for p in pages for x in p) == ids
    if count != 12:
        assert [x["id"] for p in pages for x in p] == ids[::-1]


@srs("FR-076", "FR-077")
def test_transaction_failure(client, uid, sql):
    sql("""CREATE FUNCTION fail_item() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'test'; END$$""")
    try:
        sql(
            "CREATE TRIGGER block BEFORE INSERT ON assessment_item FOR EACH ROW EXECUTE FUNCTION fail_item()"
        )
        r = client.post(TEXT, json={"text": M}, headers=user(uid))
        assert 500 <= r.status_code < 600
        assert not history(client, uid)
        assert not sql(
            "SELECT 1 FROM assessment_item i LEFT JOIN assessment a ON a.id=i.assessment_id WHERE a.id IS NULL"
        )
    finally:
        sql("DROP FUNCTION fail_item() CASCADE")


@srs("NFR-014")
def test_profile_minimization(client, uid, sql):
    scan(client, uid)
    row = sql("SELECT * FROM users WHERE telegram_id=$1", uid)[0]
    assert dict(row) == {"telegram_id": uid}
