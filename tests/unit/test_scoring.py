import pytest
from app.scoring import Reference, calculate
from support import srs

a = Reference(1, 10, 80)
b = Reference(2, 20, 50)


@srs("FR-059", "FR-060", "FR-061", "FR-063", "BR-002")
@pytest.mark.parametrize(
    "items,score,charges",
    [
        ([a], 92, [8]),
        ([a, b], 87, [8, 5]),
        ([b, a], 86, [10, 4]),
        ([a, a, b], 87, [8, 0, 5]),
        ([a, b, None], 85, [8, 7.5, 0]),
        ([None, a, a, b], 88, [0, 20 / 3, 0, 5]),
        ([Reference(1, 100, 1)], 99, [1]),
        ([Reference(1, 100, 0)], 100, [0]),
        ([Reference(1, 12.5, 20)], 98, [2.5]),
        ([Reference(1, 100, 100), b], 0, [100, 5]),
        ([Reference(1, 0.1, 100), Reference(2, 0.8, 100)], 100, [0.1, 0.4]),
    ],
)
def test_calculate(items, score, charges):
    actual, penalties = calculate(items)
    assert actual == score
    assert penalties == pytest.approx(charges)


@srs("FR-096")
@pytest.mark.parametrize(
    "items",
    [
        [],
        [Reference(1, 10, 101)],
        [Reference(1, -1, 20)],
        [Reference(1, 10, float("nan"))],
    ],
)
def test_invalid_scoring_inputs(items):
    with pytest.raises(ValueError):
        calculate(items)
