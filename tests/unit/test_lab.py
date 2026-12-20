from datetime import datetime

import pytest
from app import pipeline as P
from app.main import _judge, _sniff
from app.service import payload


@pytest.mark.parametrize(
    "end",
    [
        "пищевая ценность",
        "энергетическая ценность",
        "изготовитель",
        "производитель",
        "ГОСТ",
        "ТУ",
        "срок годности",
        "условия хранения",
    ],
)
@pytest.mark.srs("FR-044")
def test_bounds(end):
    raw = f"Сок. СОСТАВ: соль. {end} 123"
    assert P.extract(P.normalize(raw)) == [("соль", None)]


@pytest.mark.srs("FR-036", "FR-044")
def test_tree():
    raw = "вода, смесь (соль, сахар (молоко, какао)), вода"
    items = P.extract(P.normalize(raw))
    assert [p for _, p in items] == [None, None, 1, 1, 3, 3, None]
    assert items[0] == items[-1] == ("вода", None)


@pytest.mark.srs("FR-049")
def test_codes():
    s = "СВЁКЛА, агар-агар, Е-150а, E150a"
    names = [n for n, _ in P.extract(P.normalize(s))]
    assert names == ["свекла", "агар-агар", "e150a", "e150a"]


@pytest.mark.parametrize(
    "known,total,expected", [(1, 8, (0.0, True)), (1, 5, (0.3, False)), (3, 10, (0.9, False))]
)
@pytest.mark.srs("FR-021", "FR-026")
def test_ocr(known, total, expected):
    assert _judge(known, total, 0.9) == expected


@pytest.mark.srs("FR-064")
def test_ranking():
    rows = [
        dict(id=i, name=str(i), parent_item_id=None, ingredient_id=i, category_names=["тест"], penalty=p)
        for i, p in enumerate([5, 5, 9, 14], 1)
    ]
    r = payload(1, 67, datetime.now(), rows)
    assert [x["name"] for x in r["negatives"]] == ["4", "3", "1"]


@pytest.mark.parametrize(
    "data,ok",
    [
        (b"GIF89a", False),
        (b"", False),
        (bytes.fromhex("ffd8ff"), True),
        (bytes.fromhex("89504e470d0a1a0a"), True),
    ],
)
@pytest.mark.srs("FR-007", "FR-009")
def test_format(data, ok):
    assert _sniff(data) == ok
