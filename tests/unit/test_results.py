from datetime import datetime, timezone

import pytest
from app.main import _judge
from app.service import payload
from support import srs


@srs("FR-021", "FR-026")
@pytest.mark.parametrize(
    "known,n,confidence,expected",
    [
        (0, 8, 0.7, (0, True)),
        (2, 20, 1, (0, True)),
        (3, 20, 1, (0.3, False)),
        (0, 7, 1, (0.3, False)),
        (1, 4, 0.8, (0.8, False)),
        (2, 7, 0.2, (0.2, False)),
        (2, 7, 0.8, (0.3, False)),
        (3, 10, 0.6, (0.6, False)),
        (1, 1, 0, (0, False)),
    ],
)
def test_ocr_decision(known, n, confidence, expected):
    assert _judge(known, n, confidence) == expected


def result(values):
    rows = [
        dict(
            id=i,
            name=str(i),
            parent_item_id=None,
            category_names=["категория"],
            ingredient_id=i if val is not None else None,
            penalty=val,
        )
        for i, val in enumerate(values, 1)
    ]
    return payload(21, 60, datetime.now(timezone.utc), rows)


@srs("FR-064", "FR-066")
@pytest.mark.parametrize(
    "values,order",
    [
        ([0], []),
        ([None, 0], []),
        ([7], [1]),
        ([2, 8], [2, 1]),
        ([1, 3, 2], [2, 3, 1]),
        ([2, 2, 2, 2], [1, 2, 3]),
        ([4, 9, 4, 1], [2, 1, 3]),
        ([None, 5, 0, 7, 2], [4, 2, 5]),
    ],
)
def test_reasons(values, order):
    assert result(values)["negatives"] == [
        {"name": str(i), "category": "категория", "pen": values[i - 1]} for i in order
    ]


@srs("FR-054", "FR-061", "NFR-012")
@pytest.mark.parametrize("n", [0, 1, 3, 4, 5, 9, 10])
def test_unknowns(n):
    data = result([None] * n + [1] * (10 - n))
    assert data["unknownShare"] == pytest.approx(n / 10)
    assert data["unknown"] == [str(i + 1) for i in range(n)]
    assert all(int(x["name"]) > n for x in data["negatives"])
