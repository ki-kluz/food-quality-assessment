import unittest

from foodqa.domain.parser import InvalidCompositionError, parse_ingredients


class ParserTests(unittest.TestCase):
    def test_nested_ingredients_keep_order_and_duplicates(self):
        self.assertEqual(
            parse_ingredients("Состав продукта: вода, смесь (а, б (в, г)), вода."),
            ["вода", "смесь (а, б (в, г))", "вода"],
        )

    def test_retains_label_section_only(self):
        for ending in (
            "Пищевая ценность", "энергетическая ценность", "Изготовитель",
            "производитель", "ГОСТ", "ТУ", "срок годности", "условия хранения",
        ):
            with self.subTest(ending=ending):
                self.assertEqual(parse_ingredients(f"Марка. СОСТАВ: соль. {ending}: паспорт"), ["соль"])

    def test_normalization_without_marker(self):
        self.assertEqual(
            parse_ingredients(" , СВЁКЛА, Е-211, e 211, E211, Е211, агар-агар,, морская\n соль. "),
            ["свекла", "e211", "e211", "e211", "e211", "агар-агар", "морская соль"],
        )

    def test_additive_suffixes_normalize_only_inside_a_code(self):
        self.assertEqual(
            parse_ingredients("E150a, Е150а, Е-150а, E-150a, е 150с, Е150е, соус"),
            ["e150a", "e150a", "e150a", "e150a", "e150c", "e150e", "соус"],
        )

    def test_markers_are_whole_words(self):
        self.assertEqual(parse_ingredients("биосостав, тунец, густой"), ["биосостав", "тунец", "густой"])

    def test_minimum_length_applies_to_cleaned_composition_area(self):
        for text in ("ЯК.", "Этикетка. Состав продукта: ЯК. Условия хранения: сухое место."):
            with self.subTest(text=text), self.assertRaises(InvalidCompositionError):
                parse_ingredients(text)
        for text in ("СЫР.", "Этикетка. Состав продукта: СЫР. Условия хранения: сухое место."):
            with self.subTest(text=text):
                self.assertEqual(parse_ingredients(text), ["сыр"])

    def test_invalid_and_boundary_lengths(self):
        for text in (None, 123, "", "  ", "., ,", "Состав: я. ГОСТ", "я" * 5001):
            with self.subTest(text=str(text)[:20]), self.assertRaises(InvalidCompositionError):
                parse_ingredients(text)
        self.assertEqual(parse_ingredients("я" * 5000), ["я" * 5000])
