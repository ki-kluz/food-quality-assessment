import asyncio

import pytest
from app import matcher, service
from app.pipeline import extract, normalize
from support import srs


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
