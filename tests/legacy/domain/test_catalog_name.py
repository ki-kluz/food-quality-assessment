import json
import unittest
from pathlib import Path

from foodqa.domain import InvalidCompositionError, normalize_catalog_name
from foodqa.domain.parser import parse_ingredients


class CatalogNameTests(unittest.TestCase):
    def test_fixture_name_matches_equivalent_ingredient_spellings(self):
        fixture = Path(__file__).resolve().parents[3] / "docs/fixtures/admin-catalog.json"
        example = json.loads(fixture.read_text(encoding="utf-8"))[0]
        key = normalize_catalog_name(example["name"])
        self.assertEqual(key, "e150a")
        self.assertEqual(parse_ingredients("Е-150а, E150a"), [key, key])

    def test_nested_name_remains_a_single_lookup_key(self):
        key = normalize_catalog_name("  СМЕСЬ   (свёкла, масло (лён, чиа))  ")
        self.assertEqual(key, "смесь (свекла, масло (лен, чиа))")
        self.assertEqual(normalize_catalog_name(key), key)

    def test_rejects_invalid_multiple_or_unstable_entries(self):
        for name in (None, " ", "яя", "соль, сахар", "состав: состав: вода", "я" * 5001):
            with self.subTest(name=str(name)[:40]), self.assertRaises(InvalidCompositionError):
                normalize_catalog_name(name)
