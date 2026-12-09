import json
import unittest
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path

from foodqa.domain import (
    IngredientReference, InvalidCompositionError, UnrecognizedCompositionError, assess_text,
)


def reference(key, penalty):
    return IngredientReference(key, Decimal(penalty), {"категория": Decimal(100)})


class AssessmentTests(unittest.TestCase):
    def test_contract_examples(self):
        path = Path(__file__).resolve().parents[3] / "docs/fixtures/text-assessment.json"
        fixture = json.loads(path.read_text(encoding="utf-8"), parse_int=Decimal, parse_float=Decimal)
        lookup = {name: IngredientReference(**record) for name, record in fixture["references"].items()}
        for case in fixture["cases"]:
            with self.subTest(case=case["id"]):
                text = case["request"]["text"]
                if case["status"] == 200:
                    self.assertEqual(asdict(assess_text(text, lookup.get)), case["response"])
                else:
                    errors = {
                        "INVALID_TEXT": InvalidCompositionError,
                        "UNRECOGNIZED_COMPOSITION": UnrecognizedCompositionError,
                    }
                    with self.assertRaises(errors[case["response"]["error"]["code"]]):
                        assess_text(text, lookup.get)

    def test_first_reference_id_and_position_among_unknowns(self):
        shared = reference("shared", 8)
        result = assess_text("вода, вид один, вид два", {"вид один": shared, "вид два": shared}.get)
        self.assertEqual(result.score, 94)
        self.assertEqual(result.reasons[0].ingredient, "вид один")
        self.assertEqual(result.reasons[0].penalty, 6)
        self.assertEqual(result.unknown_ingredients, ["вода"])

    def test_max_category_with_sorted_tie(self):
        match = IngredientReference("a", Decimal(20), {
            "я": Decimal(70), "а": Decimal(70), "в": Decimal(10),
        })
        result = assess_text("эталон", lambda name: match)
        self.assertEqual((result.score, result.reasons[0].category), (86, "а"))

    def test_ranking_preserves_order_of_equal_penalties_and_returns_three(self):
        names = ["раз", "два", "три", "четыре"]
        lookup = {name: reference(name, p) for name, p in zip(names, [5, 6, 9, 14])}
        result = assess_text(", ".join(names), lookup.get)
        self.assertEqual([r.ingredient for r in result.reasons], ["четыре", "три", "раз"])
        self.assertEqual(result.score, 77)

    def test_score_bounds_and_zero_reasons(self):
        names = ["один", "два"]
        lookup = {name: reference(name, 100) for name in names}
        self.assertEqual(assess_text(", ".join(names), lookup.get).score, 0)
        result = assess_text("один", lambda name: reference(name, 0))
        self.assertEqual((result.score, result.reasons), (100, []))

    def test_partial_threshold_is_strict_and_counts_occurrences(self):
        lookup = {"эталон": reference("a", 0)}
        for unknown_count in (3, 4):
            with self.subTest(unknown_count=unknown_count):
                entries = ["прочее"] * unknown_count + ["эталон"] * (10 - unknown_count)
                result = assess_text(", ".join(entries), lookup.get)
                self.assertEqual(result.partial_match, unknown_count > 3)
                self.assertEqual(result.unknown_ingredients, ["прочее"] * unknown_count)

    def test_half_after_repeating_position_factor(self):
        lookup = {"эталон": reference("a", 3)}
        result = assess_text("вода, эталон, эталон, эталон", lookup.get)
        self.assertEqual(result.reasons[0].penalty, Decimal("2.5"))
        self.assertEqual(result.score, 98)
