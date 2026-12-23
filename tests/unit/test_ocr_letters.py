from app.ocr import repair_ocr_letters


def test_photo_missing_hyphen():
    assert repair_ocr_letters("таурин, l карнитин, кофеин") == "таурин, l-карнитин, кофеин"
    assert repair_ocr_letters("L – карнитин тартрат, L цистеин") == "L-карнитин тартрат, L-цистеин"
    assert repair_ocr_letters("D тагатоза") == "D-тагатоза"
    text = "витамин D, L молоко, l, карнитин, D3, L-карнитин"
    assert repair_ocr_letters(text) == text


def test_noise_symbols():
    from app.ocr import repair_symbols
    assert repair_symbols("С0став: м0л0к0, сах@р, пшеничн@я, рафинир0ванные") == "Состав: молоко, сахар, пшеничная, рафинированные"
    text = "абв@гд, 20%, B12, E300, 3-замещенный, L-карнитин"
    assert repair_symbols(text) == text


def test_photo_preposition():
    assert repair_ocr_letters("сахар, c использованием закваски") == "сахар, с использованием закваски"
    assert repair_ocr_letters("C добавлением молока") == "С добавлением молока"


def test_photo_mixed_words():
    assert repair_ocr_letters("мoлоко, cахар, вoда") == "молоко, сахар, вода"


def test_photo_preserves_codes_and_english():
    text = "витамин C сахар, витамины B12, D3, C молоко, E211, E330, L-карнитин, milk"
    assert repair_ocr_letters(text) == text
