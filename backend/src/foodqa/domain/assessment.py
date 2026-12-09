"""Deterministic assessment of a composition against an injected reference lookup."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from math import floor

from .parser import parse_ingredients


class UnrecognizedCompositionError(ValueError):
    """The composition was valid but none of its entries matched a reference."""


@dataclass(frozen=True)
class IngredientReference:
    id: str
    base_penalty: Decimal
    category_weights: Mapping[str, Decimal]


@dataclass(frozen=True)
class Reason:
    ingredient: str
    category: str
    penalty: Decimal


@dataclass(frozen=True)
class Assessment:
    score: int
    ingredients: list[str]
    unknown_ingredients: list[str]
    reasons: list[Reason]
    partial_match: bool


def assess_text(text: str, lookup: Callable[[str], IngredientReference | None]) -> Assessment:
    ingredients = parse_ingredients(text)
    count = len(ingredients)
    unknown = []
    seen_ids = set()
    penalties = []
    total = Fraction(0)

    for position, ingredient in enumerate(ingredients):
        reference = lookup(ingredient)
        if reference is None:
            unknown.append(ingredient)
            continue
        if reference.id in seen_ids:
            continue
        seen_ids.add(reference.id)
        weights = reference.category_weights
        weight = max(weights.values())
        category = min(name for name in weights if weights[name] == weight)
        factor = 1 - Fraction(position, 2 * (count - 1)) if count > 1 else 1
        penalty = Fraction(reference.base_penalty) * Fraction(weight) * factor / 100
        if penalty > 0:
            penalties.append((penalty, ingredient, category))
        total += penalty

    if not seen_ids:
        raise UnrecognizedCompositionError

    # Rank and round exact fractions; a repeating position factor may still give a half.
    penalties.sort(key=lambda item: item[0], reverse=True)
    reasons = [
        Reason(ingredient, category, Decimal(penalty.numerator) / Decimal(penalty.denominator))
        for penalty, ingredient, category in penalties[:3]
    ]
    remaining = max(0, min(100, 100 - total))
    score = floor(remaining + Fraction(1, 2))
    return Assessment(score, ingredients, unknown, reasons, 10 * len(unknown) > 3 * count)
