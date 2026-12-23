import asyncio

import pytest
from app import matcher, service
from app.pipeline import extract, normalize
from support import srs


def test_manual_repair_only_trims_extra_final_letters():
    idx = matcher.Index([("агава", 1), ("сахар", 2), ("молоко", 3), ("кристалл", 4)])
    flat = extract(normalize("авава, сахарр, молокооо, кристалл", ocr=False))
    result = idx.refine_manual(flat)
    assert [name for name, _ in result] == ["авава", "сахар", "молоко", "кристалл"]
    assert idx.find(result[0][0]) is None
    assert idx.refine([("авава", None)]) == [("авава", None)]
    assert idx.refine_manual([("сахра", None)]) == [("сахра", None)]
    assert idx.refine([("сахра", None)]) == [("сахар", None)]


@pytest.fixture(scope="module")
def catalog_index():
    import json
    from pathlib import Path

    source = (Path(__file__).resolve().parents[2] / "db/ingredients.js").read_text(encoding="utf-8")
    records = json.loads(source[source.index("["):source.rindex("]") + 1])
    return matcher.Index([(alias, r["n"]) for r in records for alias in [r["n"], *r["a"]]])


@pytest.mark.parametrize("ocr", [True, False])
@pytest.mark.parametrize(("text", "expected"), [
    ("витамин bвитамины, 1, витамин b6, витамин b12, кофеин", ["витамины b1 b6 b12", "кофеин"]),
    ("витамин B1, витамин B6, витамин B12", ["витамины b1 b6 b12"]),
    ("витамины, b6,b12 сахар", ["витамины b6 b12", "сахар"]),
    ("витамины (B6, B12) экстракт корня женьшеня", ["витамины b6 b12", "экстракт корня женьшеня"]),
    ("витамины В6, В12, E211, кофеин", ["витамины в6 в12", "e211", "кофеин"]),
    ("вода, краситель, каротина", ["вода", "краситель каротина"]),
    ("вода, аскорбиновая, кислота, молочная, натуральный, соевый, соль",
     ["вода", "аскорбиновая кислота", "соль"]),
    ("вода, настой, магний, сухое, растительный, молоко", ["вода", "настой", "магний", "молоко"]),
])
def test_label_ingredients(catalog_index, ocr, text, expected):
    refine = catalog_index.refine if ocr else catalog_index.refine_manual
    assert refine(extract(normalize(text, ocr=ocr))) == [(n, None) for n in expected]


@pytest.mark.parametrize(("raw", "names"), [
    ("НАТУРАЛЬНЫЙ КОФЕИН (B Т,Ч: 8 ГУАРАНА)", ["натуральный кофеин", "гуарана"]),
    ("вода, 8, гуарана, 123, 452, сахар", ["вода", "гуарана", "сахар"]),
    ("витамины B6 B12, E211, цитрат натрия 3-замещенный, омега-3",
     ["витамины b6 b12", "e211", "цитрат натрия 3-замещенный", "омега-3"]),
])
def test_ocr_numeric_noise(catalog_index, raw, names):
    items = catalog_index.refine(extract(normalize(raw)))
    assert catalog_index.merge([items]) == names


@pytest.mark.parametrize("text, key", [
    ("сахарный колер I","e150a"), ("колер 2","e150b"),
    ("краситель сахарный колер III","e150c"), ("сахарный колерIV","e150d"),
    ("пирофосфат (iii)","e450"), ("E450(i)","e450"),
    ("мука пшеничная хлебопекарная I сорта","мука пшеничная"),
])
def test_roman_labels(catalog_index, text, key):
    for ocr in (False, True):
        refine = catalog_index.refine if ocr else catalog_index.refine_manual
        items = refine(extract(normalize(text, ocr=ocr)))
        assert len(items) == 1
        assert catalog_index.find(items[0][0])[0] == key


def test_isomaltooligosaccharide(catalog_index):
    for stem in ("изомальто", "изомальто-", "изомальто "):
        for suffix in ("олигосахарид", "олигосахариды"):
            name = stem + suffix
            assert catalog_index.find(name)[0] == "изомальтоолигосахарид"
            assert catalog_index.refine_manual(extract(normalize(name, ocr=False))) == [(name, None)]
    assert catalog_index.find("изомальт")[0] == "изомальт"


@pytest.mark.parametrize("ocr", [True, False])
def test_noisy_margarine(catalog_index, ocr):
    from app.ocr import repair_symbols
    text = "С0став: мука пшеничн@я в/с, маргарин (масла растительные рафинир0ванные дезодорированные, в т.ч. гидрогенизированные, вода, эмульгаторы Е471, Е322), сахар-песок, меланж яичный, консерванты: сорбат калия (Е 202), бензоат натрия (E211)."
    flat = extract(normalize(repair_symbols(text), ocr=ocr))
    items = catalog_index.refine(flat) if ocr else catalog_index.refine_manual(flat, structured=True)
    names = [name for name, _ in items]
    assert "мука пшеничная высшего сорта" in names
    assert "растительные масла в том числе гидрогенизированные" in names
    assert catalog_index.find("растительные масла в том числе гидрогенизированные")[0] == "гидрогенизированные жиры"
    assert "бензоат натрия" in names


def test_carotene_and_vitamin_aliases(catalog_index):
    assert catalog_index.find("краситель каротина") == ("e160a", "краситель каротина", 1.0)
    assert catalog_index.find("витамины b6 b12")[0] == "витамины"


@pytest.mark.parametrize(("candidate", "accept"), [
    ((20, 22, 20, 19), True),    # доля ниже, но два новых ингредиента и один неизвестный
    ((18, 20, 18, 18), False),   # только добавился шум
    ((2, 2, 2, 2), False),       # потеря большей части состава
    ((20, 22, 18, 17), False),   # повторы
    ((20, 25, 20, 19), False),   # слишком много новых неизвестных
    ((18, 19, 18, 18), True),    # стало больше точных совпадений
    ((18, 19, 18, 17), False),   # изменений нет
    ((18, 18, 18, 17), True),    # убрали шум
])
def test_llm_selection(candidate, accept):
    original = matcher.CompositionQuality(18, 19, 18, 17)
    assert matcher.CompositionQuality(*candidate).improves_on(original) is accept


def test_llm_quality_counts_aliases_once(catalog_index):
    quality = matcher.CompositionQuality.measure(catalog_index, [
        "краситель каротина", "e160a", "витамины b6 b12", "жспота"])
    assert quality == matcher.CompositionQuality(3, 4, 2, 1)


def test_llm_detects_missing_names_even_if_every_parsed_item_is_known(catalog_index):
    raw = "Вода, сахар, соль, (добавки}' ТАУРИН; ВИТАМИНЫ (36,B7] ЭКСТРАКТ КОРНЯ ЖЕНЬШЕНЯ, кофеин"
    names = ["вода", "сахар", "соль", "витамины", "кофеин"]
    before = matcher.CompositionQuality.measure(catalog_index, names, [raw, raw])
    assert before.coverage == 5 / 7
    after = matcher.CompositionQuality.measure(catalog_index, names + ["таурин", "женьшень"], [raw])
    assert after.coverage == 1
    assert after.improves_on(before)


@pytest.mark.parametrize("heading", ["Пищевая", "Пищевая ценность", "Пищевая и энергетическая ценность"])
def test_nutrition_heading_after_ingredients(heading):
    text = f"Состав: вода, соль пищевая, пищевая сода, сахар. {heading} на 100 г: жиры, белки"
    assert extract(normalize(text)) == [(n, None) for n in ("вода", "соль пищевая", "пищевая сода", "сахар")]


def test_fructose_is_separate_from_plants_and_syrups(catalog_index):
    idx = catalog_index
    assert idx.find("фруктоза")[0] == "фруктоза"
    assert idx.find("сироп агавы")[0] == "сироп агавы"
    assert idx.find("мальтоза")[0] == "мальтоза"
    for word in ("авава", "агава", "топинамбур"):
        assert idx.find(word) is None
        assert idx.refine([(word, None)]) == [(word, None)]


@pytest.fixture
def index():
    return matcher.Index(
        [
            ("соль", 1),
            ("морская соль", 2),
            ("сахар", 3),
            ("сахароза", 3),
            ("лимонная кислота", 4),
            ("e330", 4),
            ("вода", 5),
            ("молоко", 6),
        ]
    )


@srs("FR-049", "FR-052")
@pytest.mark.parametrize(
    "word, expected",
    [
        ("СОЛЬ", 1),
        (" соль  ", 1),
        ("соли", 1),
        ("соль морская", 2),
        ("морской соли", 2),
        ("мелкая морская соль", 2),
        ("сахароза", 3),
        ("сахар белый", 3),
        ("кислота лимонная", 4),
        ("лимонной кислоты", 4),
        ("E330", 4),
        ("регулятор кислотности e330", 4),
        ("минеральная вода", 5),
        ("молока", 6),
        ("", None),
        ("и", None),
        ("абракадабра", None),
        ("сахарин", None),
        ("e331", None),
        ("фосфорная кислота", None),
    ],
)
def test_dictionary(index, word, expected):
    match = index.find(word)
    assert (match[0] if match else None) == expected


@srs("FR-044", "FR-049")
@pytest.mark.parametrize(
    "raw, expected",
    [
        ("сахар соль", ["сахар", "соль"]),
        ("лимонная кислота вода", ["лимонная кислота", "вода"]),
        ("сахра, молоко", ["сахар", "молоко"]),
        ("сахарин, соль", ["сахарин", "соль"]),
        ("сахар (сахароза)", ["сахар"]),
        ("лимонная кислота (Е330)", ["лимонная кислота"]),
        ("смесь (вода)", ["смесь", "вода"]),
        ("молоко (пастеризованное)", ["молоко"]),
        ("лимонная, кислота", ["лимонная кислота"]),
        ("ы, соль, ц", ["соль"]),
        (
            "соль, вода, молоко, храните упаковку вдали от прямых солнечных лучей",
            ["соль", "вода", "молоко"],
        ),
    ],
)
def test_refine(index, raw, expected):
    actual = index.refine(extract(normalize(raw)))
    assert [word for word, _ in actual] == expected


@srs("FR-049", "FR-052")
@pytest.mark.parametrize("similarity, found", [(0.849, False), (0.85, True), (0.851, True)])
def test_vector_threshold(similarity, found, monkeypatch):
    class ReferenceDB:
        async def fetchrow(self, query, *args):
            if "AS sim" in query:
                return dict(ingredient_id=4, alias_text="сахар", sim=similarity)
            return dict(id=4, base_penalty=8, weight=100, cats=["сладкое"])

    monkeypatch.setattr(matcher, "_IDX", matcher.Index([]))
    monkeypatch.setattr(service, "embed", lambda texts: [[0.0] * 384])
    actual = asyncio.run(service.match_one(ReferenceDB(), "сахарр"))
    assert (actual is not None) == found
    if found:
        assert actual["iid"] == 4


@srs("FR-020", "FR-021")
@pytest.mark.parametrize(
    "texts,expected",
    [
        ([], []),
        (["соль, вода", "соль"], ["соль", "вода"]),
        (["вода", "сахар, соль"], ["сахар", "соль", "вода"]),
        (["сахар, молоко", "сахароза"], ["сахар", "молоко"]),
        (["соль", "мусор"], ["соль"]),
    ],
)
def test_merge_readings(index, texts, expected):
    assert index.merge([extract(normalize(t)) for t in texts]) == expected


@srs("FR-049", "FR-052")
@pytest.mark.parametrize("word,fixed", [("молокоо", "молоко"), ("сахарр", "сахар"), ("сахарин", None)])
def test_duplicated_last_letter(index, word, fixed):
    assert index._repair(word) == fixed
