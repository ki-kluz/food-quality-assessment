import pytest
from support import M, X, srs


def test_quoted_label(home):
    label = (
        "Молоко нормализованное, "
        "наполнитель фруктовый «Груша» (кусочки груши быстрозамороженные, "
        "сахар, "
        "глюкозно-фруктозный сироп, "
        "вода питьевая, "
        "загуститель – пектины (цитрусовый), "
        "натуральный ароматизатор (тип «Груша»), "
        "сок лимонный концентрированный, "
        "сок морковный концентрированный), "
        "закваска молочнокислых микроорганизмов."
    )
    home.click("#bText")
    with home.expect_response("**/scans/preview") as preview:
        home.fill("#ta", label)
    assert preview.value.ok and home.input_value("#ta") == label
    with home.expect_response("**/scans/text") as scan:
        home.click("#bEval")
    result = scan.value.json()
    assert result["rated"]
    assert result["ingredients"] == [
        "молоко нормализованное", "наполнитель фруктовый груша",
        "кусочки груши быстрозамороженные", "сахар", "глюкозно-фруктозный сироп",
        "вода питьевая", "загуститель пектины", "натуральный ароматизатор",
        "сок лимонный концентрированный", "сок морковный концентрированный",
        "закваска молочнокислых микроорганизмов",
    ]
    home.wait_for_selector("#result.on")


def test_partial_word_boundaries(home, origin, uid):
    from support import user

    home.click("#bText")
    for raw, expected in [
        ("аброкадбра соль молоко сахар", "аброкадбра, соль, молоко, сахар"),
        ("молоко аброкадбра сахар", "молоко, аброкадбра, сахар"),
        ("мука из твёрдой пшеницы вода питьевая", "мука из твёрдой пшеницы, вода питьевая"),
        ("цитрусовый сок молоко сахар", "цитрусовый сок, молоко, сахар"),
        ("натуральный сахар свежее молоко", "натуральный сахар, свежее молоко"),
        ("свежий цитрусовый сок соль", "свежий цитрусовый сок, соль"),
        ("лимонная кислота морская соль аброкадбра", "лимонная кислота, морская соль, аброкадбра"),
        ("натриевая соль молоко", "натриевая соль, молоко"),
        ("натриевая соль цикламовой кислоты сахар", "натриевая соль цикламовой кислоты, сахар"),
    ]:
        home.fill("#ta", raw)
        home.wait_for_function("s => document.querySelector('#ta').value === s", arg=expected)
        resp = home.request.post(origin + "/api/v1/scans/text", headers=user(uid), data={"text": raw})
        assert resp.status == 200
        assert resp.json()["full"].lower() == expected.replace("ё", "е")
        if "цитрусовый сок" in raw or "свежее молоко" in raw:
            assert resp.json()["unknown"] == []
        if raw == "натриевая соль молоко":
            assert "натриевая соль" in resp.json()["unknown"]


def test_vitamin_allowlist(home, origin, uid):
    from support import user

    home.click("#bText")
    for valid, values in [
        (True, ["Витамин B, D3", "витамины А, В12, D2, K1, K2, PP", "B8, B9, B12", "витамин C, E211"]),
        (False, ["Витамин B, D34", "Витамин B, D345", "витамин Д99", "B11", "K3", "витамин А12"]),
    ]:
        for text in values:
            home.fill("#ta", text)
            assert home.is_enabled("#bEval") == valid, text
            for path in ("preview", "text") if not valid else ("preview",):
                response = home.request.post(origin + "/api/v1/scans/" + path,
                                             headers=user(uid), data={"text": text})
                assert response.status == (200 if valid else 422), text


def test_low_confidence_example(home):
    home.click("#bText")
    home.fill("#ta", "молоко, сахар, абракадабра")
    with home.expect_response("**/scans/text") as response:
        home.click("#bEval")
    data = response.value.json()
    assert data["rated"] and data["unknownShare"] == pytest.approx(1 / 3)
    home.wait_for_selector("#mAlert.on")
    assert home.text_content("#aT") == "Низкая достоверность оценки"
    home.click("#aR button")
    assert home.is_visible("#result.on")


@srs("UI-002", "UI-050")
def test_policy(page):
    page.click(".pol")
    text = page.inner_text("#mPol").lower()
    assert all(x in text for x in ("фото", "удаляется", "telegram", "состав", "результат"))


@srs("UI-005", "UI-010", "UI-011")
def test_open_text(home):
    assert "ввести текст" in home.inner_text("#bText").lower()
    home.click("#bText")
    assert home.is_editable("#ta") and home.inner_text("#bEval").lower() == "оценка"


@srs("UI-006", "UI-007", "FR-001", "FR-002")
@pytest.mark.parametrize("button,field", [("#bGal", "fGal"), ("#bCam", "fCam")])
def test_choose_input(home, button, field):
    with home.expect_file_chooser() as file:
        home.click(button)
    assert file.value.element.get_attribute("id") == field
    assert not file.value.is_multiple()


@srs("UI-010", "UI-011", "UI-012")
@pytest.mark.parametrize("value,enabled", [("", False), ("  ", False), ("\n", False), ("соль", True)])
def test_submit_state(home, value, enabled):
    home.click("#bText")
    home.fill("#ta", "молоко")
    home.fill("#ta", value)
    assert home.is_enabled("#bEval") == enabled


@srs("FR-046", "FR-047", "UI-053", "UI-054", "UI-055")
def test_recovery(home):
    home.click("#bText")
    home.fill("#ta", "яя")
    home.click("#bEval")
    home.wait_for_selector("#mAlert.on")
    message = home.inner_text("#mAlert").lower()
    assert "ещё раз" in message and "422" not in message and "http" not in message
    home.click("#aR button")
    home.fill("#ta", M)
    home.click("#bEval")
    home.wait_for_selector("#result.on")


@srs("UI-016", "UI-017", "UI-018", "UI-019", "UI-022", "FR-063")
def test_result_scale(result):
    score = result.inner_text("#rs")
    number, maximum = score.split("/")
    assert number.isdecimal() and 0 <= int(number) <= 100 and maximum == "100"
    assert "Общая оценка" in result.inner_text("#result")
    assert result.eval_on_selector("#rb", "e => e.style.width") == number + "%"
    assert result.eval_on_selector("#rb", "e => e.style.backgroundColor") == result.eval_on_selector(
        "#rs", "e => e.style.color"
    )


@srs("UI-020", "UI-021", "UI-022")
@pytest.mark.parametrize(
    "value,color,title",
    [
        (0, "217, 83, 79", "низкая"),
        (49, "217, 83, 79", "низкая"),
        (50, "232, 166, 58", "средняя"),
        (79, "232, 166, 58", "средняя"),
    ],
)
def test_boundaries(home, value, color, title):
    # Вход для независимой проверки представления, без зависимости от дефекта формулы.
    home.route(
        "**/scans/text",
        lambda r: r.fulfill(json={"id": 1, "score": value, "full": M, "ingredients": M.split(", ")}),
    )
    home.click("#bText")
    home.fill("#ta", M)
    home.click("#bEval")
    home.wait_for_selector("#result.on")
    assert home.inner_text("#rs") == f"{value}/100"
    assert color in home.get_attribute("#rs", "style") and color in home.get_attribute("#rb", "style")
    assert title + " оценка" in home.inner_text("#rl").lower()


@srs("UI-023", "UI-024", "UI-032", "UI-034", "UI-041", "NFR-008")
def test_result_blocks(result):
    text = result.inner_text("#result").lower()
    assert all(
        x in text
        for x in ("полный состав", "неизвестные ингредиенты", "не является медицинским заключением")
    )
    assert result.inner_text("#rf").lower() == M
    assert result.inner_text("#ru").lower() == "отсутствуют"


@srs("UI-025", "UI-026", "UI-027", "UI-028", "UI-029", "FR-064")
def test_factors(result):
    assert "положительные факторы" in result.inner_text("#result").lower()
    assert "отрицательные факторы" in result.inner_text("#result").lower()
    assert result.locator("#rp ol li").count() == 1
    assert result.locator("#rn ol li").count() == 2
    assert "сахар" in result.locator("#rn ol li").first.inner_text().lower()


@srs("UI-031")
def test_empty_factors(home):
    home.click("#bText")
    home.fill("#ta", "сахар")
    home.click("#bEval")
    home.wait_for_selector("#result.on")
    assert home.inner_text("#rp").lower() == "отсутствуют"


@srs("UI-036", "UI-037")
def test_weights_help(result):
    result.click("#bHow")
    result.wait_for_selector("#mHow.on")
    text = result.inner_text("#mHow").lower()
    assert result.locator("#tbl tr").count() > 1
    assert (
        "вес" in result.locator("#tbl tr").first.inner_text().lower()
        and "100" in text
        and "штраф" in text
    )


@srs("FR-069", "FR-070", "UI-014")
def test_home_again(result):
    result.click("#result [data-go=home]")
    assert result.is_visible("#home.on #bText")


@srs("UI-015", "UI-059", "FR-068", "FR-075", "NFR-023")
def test_llm_unavailable(result):
    original = result.inner_text("#rs"), result.inner_text("#rn")
    result.click("#bAI")
    result.wait_for_selector("#mAlert.on")
    assert "недоступно" in result.inner_text("#mAlert").lower()
    result.click("#aR button:last-child")
    assert (result.inner_text("#rs"), result.inner_text("#rn")) == original


@srs("UI-038", "UI-039", "UI-040", "FR-074", "BR-002")
def test_llm_dialog(result):
    old = result.inner_text("#rs")
    pending = []
    result.route("**/explain", pending.append)
    with result.expect_request("**/explain"):
        result.click("#bAI")
    result.wait_for_selector("#mAI.on #aiBody .spin")
    pending[0].fulfill(json={"data": {"negatives": [{"name": "сахар", "text": "источник энергии"}]}})
    result.wait_for_selector("#mAI.on #aiBody li")
    assert "источник энергии" in result.inner_text("#aiBody")
    result.click("#mAI [data-close]")
    assert result.inner_text("#rs") == old and result.is_visible("#result.on")


@srs("UI-032", "UI-033", "UI-058", "FR-054", "FR-056", "NFR-012")
@pytest.mark.parametrize("unknown", [3])
def test_partial(home, unknown):
    home.click("#bText")
    home.fill("#ta", ", ".join(["молоко"] * (10 - unknown) + [X] * unknown))
    home.click("#bEval")
    home.wait_for_selector("#result.on")
    assert home.inner_text("#ru").count(X) == unknown
    assert not home.is_visible("#mAlert.on")


@srs("UI-051", "NFR-003")
def test_wait_for_text(home):
    pending = []
    home.route("**/scans/text", pending.append)
    home.click("#bText")
    home.fill("#ta", M)
    home.click("#bEval")
    home.wait_for_selector("#mLoad.on")
    home.wait_for_timeout(3200)  # требование NFR-003 задаёт порог 3 с
    assert home.is_visible("#mLoad.on .spin")
    pending[0].fulfill(json={"id": 1, "score": 91, "full": M})
    home.wait_for_selector("#result.on")
    assert not home.is_visible("#mLoad.on")


@srs("NFR-009")
@pytest.mark.parametrize("text", ["молоко", "соль", "сахар, молоко"])
def test_no_absolute_claims(home, text):
    home.click("#bText")
    home.fill("#ta", text)
    home.click("#bEval")
    home.wait_for_selector("#result.on")
    message = home.inner_text("#result").lower()
    assert "безопасен" not in message and "опасен" not in message and "опасный" not in message


@srs("FR-059", "FR-060", "FR-063")
@pytest.mark.parametrize("text,expected", [(M, 94), ("сахар, соль", 92), ("соль, сахар", 95),
                                             ("сахар, сахар, соль", 92), ("сахар, соль, абракадабра", 91)])
def test_demo_scoring(page, origin, text, expected):
    page.goto(origin + "/?demo=1")
    page.click(".start")
    page.click("#bText")
    page.fill("#ta", text)
    page.click("#bEval")
    page.wait_for_selector("#result.on")
    assert page.inner_text("#rs") == f"{expected}/100"
    assert page.inner_text("#rf").lower() == text
