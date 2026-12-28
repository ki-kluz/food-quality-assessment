from support import API, HISTORY, scan, user, users

PATH = API + "profile/stats"


def test_personal_stats(client, sql, uid):
    def stats(period="month"):
        response = client.get(PATH, headers=user(uid), params={"period": period, "tz": "UTC"})
        assert response.is_success, response.text
        return response.json()

    assert stats()["average"] is None
    scan(client, next(users))
    ids = []
    for score in [0, 49, 50, 79, 80, 100]:
        aid = scan(client, uid, "сахар, сахар, соль")["id"]
        sql("UPDATE assessment SET score=$1 WHERE id=$2", score, aid)
        ids.append(aid)
    assert not scan(client, uid, "сахар, абракадабра")["rated"]
    for period in ["day", "month", "all"]:
        data = stats(period)
        assert data["total"] == sum(x["count"] for x in data["bars"]) == 6
        assert data["ranges"] == [2, 2, 2] and data["average"] == 60
        assert data["ingredient"]["count"] == data["category"]["count"] == 6
    client.delete(f"{HISTORY}/{ids[1]}", headers=user(uid))
    assert stats()["total"] == 5
    sql("UPDATE assessment SET created_at=now()-interval '40 days' WHERE user_id=$1", uid)
    assert stats()["total"] == 0 and stats("all")["total"] == 5
    client.delete(HISTORY, headers=user(uid))
    assert stats("all")["bars"] == []
    for params in [{"period": "year"}, {"tz": "../etc"}]:
        assert client.get(PATH, headers=user(uid), params=params).status_code == 422


def test_local_midnight(client, sql, uid):
    for boundary in ("month", "day"):
        for delta in ("-1 second", "0 seconds"):
            aid = scan(client, uid, "вода")["id"]
            sql("""UPDATE assessment SET created_at=
                (date_trunc($1,now() AT TIME ZONE 'Asia/Tokyo') AT TIME ZONE 'Asia/Tokyo')
                + $2::text::interval WHERE id=$3""", boundary, delta, aid)
        data = client.get(PATH, headers=user(uid), params={"period": boundary, "tz": "Asia/Tokyo"}).json()
        assert data["total"] == data["bars"][0]["count"] == 1
        assert data["ingredient"] is None
        client.delete(HISTORY, headers=user(uid))
