"""Сопоставление полного перечня ингредиентов с семью этикетками."""

from pathlib import Path

import pytest

from support import PHOTO, TEXT, srs, user

PHOTOS = Path(__file__).resolve().parents[1] / "data" / "photos"


@pytest.fixture(scope="module")
def offline_ocr(isolated):
    from app import config, ocr

    assert not config.LLM_API_KEY and not config.LLM_CLEAN
    ocr.warmup()


@srs("FR-005", "FR-007", "FR-012", "FR-020", "FR-021")
@pytest.mark.parametrize(
    "filename, expected",
    [
        pytest.param("01_Молоко.jpg", "молоко цельное, молоко обезжиренное", id="milk"),
        pytest.param("02_Сметана.jpg", "сливки нормализованные, закваска", id="sour-cream"),
        pytest.param("03_Масло.jpg", "пастеризованные сливки", id="butter-label"),
        pytest.param("04_масло2.0.jpg", "пастеризованные сливки", id="butter-crop"),
        pytest.param("05_Спагетти_Шебекинские.jpg", "мука из твердой пшеницы, вода питьевая", id="spaghetti"),
        pytest.param("06_Горошек_Bonduelle.jpg", "зеленый горошек, вода питьевая, сахар, соль", id="peas"),
        pytest.param("07_Яблочное_пюре.jpg", "яблочное пюре, яблочный сок, вода питьевая", id="apple-puree"),
    ],
)
def test_photo_ocr(offline_ocr, client, uid, filename, expected):
    data = (PHOTOS / filename).read_bytes()
    response = client.post(
        PHOTO, headers=user(uid), files={"image": (filename, data, "image/jpeg")}
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["ai_cleaned"] is False
    assert 0 < result["confidence"] <= 1

    def ingredients(text):
        return [" ".join(part.casefold().replace("ё", "е").split()) for part in text.split(",")]

    assert ingredients(result["text"]) == expected.split(", "), filename
    if "мука из твердой пшеницы" in expected:
        assert "глютен" in result["label_note"].casefold()
    # Повторяем подтверждение текста пользователем. Проверяем и границы после разбора.
    scan = client.post(TEXT, headers=user(uid), json={"text": result["text"]})
    assert scan.status_code == 200, scan.text
    assert scan.json()["ingredients"] == expected.split(", "), filename
