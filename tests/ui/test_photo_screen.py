import pytest
from support import M, srs


def select(page, label):
    page.set_input_files("#fGal", dict(name="М.png", mimeType="image/png", buffer=label))


def test_photo_preposition_and_label_note(home, label):
    text = "Мука из твердой пшеницы, вода питьевая"
    note = "Содержит натуральный белок злаковых культур — глютен."
    home.route("**/scans/image", lambda r: r.fulfill(json={
        "text": text, "confidence": 0.9, "label_note": note,
    }))
    with home.expect_response("**/scans/preview"):
        select(home, label)
    assert home.input_value("#ta") == text
    assert note not in home.inner_text("#textS")
    assert home.locator("#labelNote").count() == 0
    with home.expect_response("**/scans/text") as scan:
        home.click("#bEval")
    assert scan.value.json()["ingredients"] == ["мука из твердой пшеницы", "вода питьевая"]
    assert not scan.value.json()["unknown"]
    home.wait_for_selector("#result.on")
    assert note not in home.inner_text("#result")


@srs("FR-023", "FR-025")
@pytest.mark.parametrize("confidence", [0.01, 0.59])
def test_confirm_text(home, label, confidence):
    home.route("**/scans/image", lambda r: r.fulfill(json={"text": M, "confidence": confidence}))
    select(home, label)
    home.wait_for_selector("#mAlert.on")
    assert home.input_value("#ta") == M
    home.click("#aR button")
    home.fill("#ta", "молоко, сахар")
    home.click("#bEval")
    home.wait_for_selector("#result.on")
    assert home.inner_text("#rf").lower() == "молоко, сахар"


@srs("FR-026", "FR-027", "UI-056")
@pytest.mark.parametrize("status", [200, 422])
def test_retry(home, label, status):
    home.route("**/scans/image", lambda r: r.fulfill(status=status, json={"text": "", "confidence": 0}))
    select(home, label)
    home.wait_for_selector("#mAlert.on")
    assert "переснять" in home.inner_text("#mAlert").lower()
    home.click("#aR button:first-child")
    assert home.is_editable("#ta")


@srs("FR-011", "UI-053", "UI-055", "UI-057")
@pytest.mark.parametrize(
    "mime,size,word", [("image/gif", 12, "формат"), ("image/jpeg", 10000001, "10 мб"), ("image/jpeg", 10485761, "10 мб")]
)
def test_rejected(home, mime, size, word):
    home.set_input_files("#fGal", dict(name="photo", mimeType=mime, buffer=bytes(size)))
    home.wait_for_selector("#mAlert.on")
    assert word in home.inner_text("#mAlert").lower()
    buttons = home.inner_text("#aR").lower()
    assert "фото" in buttons and "текст" in buttons


@srs("FR-006", "NFR-003", "UI-051")
def test_wait_for_photo(home, label):
    pending = []
    home.route("**/scans/image", pending.append)
    select(home, label)
    home.wait_for_selector("#photoS.on")
    home.wait_for_timeout(3200)
    assert "загружаем" in home.inner_text("#photoS.on").lower()
    pending[0].fulfill(json={"text": M, "confidence": 0.59})
    home.wait_for_selector("#textS.on")
    assert not home.is_visible("#photoS.on")


@srs("FR-005", "FR-020", "FR-021", "FR-025", "NFR-022")
def test_real_photo_and_text(home, label):
    home.click("#bText")
    home.fill("#ta", M)
    home.click("#bEval")
    home.wait_for_selector("#result.on")
    previous = [home.inner_text(s) for s in ("#rs", "#rn", "#rf")]
    home.click("#result [data-go=home]")
    select(home, label)
    home.wait_for_selector("#textS.on,#result.on", timeout=30000)
    if home.is_visible("#textS.on"):
        assert home.input_value("#ta").lower() == M
        home.click("#bEval")
        home.wait_for_selector("#result.on")
    assert [home.inner_text(s) for s in ("#rs", "#rn", "#rf")] == previous
