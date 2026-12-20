import pytest

v = "/api/v1/"
scan = v + "scans/text"
history = v + "history"
admin = v + "admin/"
A, B, X = "эталон а", "эталон б", "абракадабра"
M = "молоко, сахар, соль"

def user(n):
    return {"X-Dev-User": str(n)}

def request(c, method, url, status, uid=9001, **args):
    headers = user(uid) if uid else {}
    r = c.request(method, url, headers=headers, **args)
    print(method, url, "->", r.status_code)
    assert r.status_code == status
    return r.json()

@pytest.mark.srs('FR-045', 'FR-046', 'FR-076', 'FR-083', 'NFR-015', 'BR-004')
def test_api(client):
    c = client
    request(c, "GET", history, 401, None)
    request(c, "POST", admin+"ingredients", 403, json=[])
    request(c, "POST", scan, 422, json={"text":"яя"})
    p = request(c, "POST", v+"scans/preview", 200,
                json={"text":M})
    assert p["flagged"] == ["сахар", "соль"]
    r = request(c, "POST", scan, 200, json={"text":M})
    assert r["score"] == 91
    path = history + "/" + str(r["id"])
    request(c, "GET", path, 404, 9002)
    assert request(c, "GET", path, 200)["score"] == 91
    request(c, "DELETE", path, 200)
    request(c, "GET", path, 404)

@pytest.fixture(scope="module")
def catalog(client):
    data = []
    for name, penalty in [(A, 10), (B, 20)]:
        data.append(dict(name=name, category=name,
                         penalty=penalty, is_additive=False))
    r = client.post(admin+"ingredients", headers=user(42),
                    json=data)
    assert r.status_code == 200
    for name, weight in [(A, 80), (B, 50)]:
        r = client.put(admin+"categories/"+name,
                       headers=user(42), json={"weight":weight})
        assert r.status_code == 200
    return client

@pytest.mark.parametrize("items,expected", [
    ([A, B], 87), ([B, A], 86),
    ([A, A, B], 87), ([A, B, X], 85)
], ids=["AB", "BA", "AAB", "ABX"])
@pytest.mark.srs('FR-060', 'FR-063', 'BR-002')
def test_formula(catalog, items, expected):
    data = {"text":", ".join(items)}
    r = catalog.post(scan, headers=user(9003), json=data)
    assert r.status_code == 200
    result = r.json()
    assert result["rated"] is True
    actual = result["score"]
    label = ", ".join({A:"А", B:"Б", X:"Х"}[i] for i in items)
    pens = [x["pen"] for x in result["negatives"]]
    print(f"{label:9} SD={expected}  API={actual}  штрафы={pens}")
    assert actual == expected
