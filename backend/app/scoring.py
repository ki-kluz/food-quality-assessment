"""Расчёт по SD §4. Позиции считаются до исключения повторов и неизвестных."""

from dataclasses import dataclass
from fractions import Fraction
from typing import Sequence


@dataclass(frozen=True)
class Reference:
    ingredient_id: int
    base: float
    weight: float  # максимальный вес категории в процентах


def calculate(items: Sequence[Reference | None]) -> tuple[int, list[float]]:
    n = len(items)
    if not n:
        raise ValueError("Пустой состав")
    seen = set()
    charges = [Fraction(0)] * n
    for index, ref in enumerate(items):
        if ref is None or ref.ingredient_id in seen:
            continue
        if not (0 <= ref.base <= 100 and 0 <= ref.weight <= 100):
            raise ValueError("Штраф и вес должны быть в диапазоне 0–100")
        seen.add(ref.ingredient_id)
        position = 1 if n == 1 else 1 - Fraction(index, 2 * (n - 1))
        charges[index] = (
            Fraction(str(ref.base)) * Fraction(str(ref.weight)) * position / 100
        )

    # Отрицательный итог в любом случае ограничивается нулём.
    remaining = max(0, 100 - sum(charges))
    score = int(remaining + Fraction(1, 2))
    return score, [float(charge) for charge in charges]
