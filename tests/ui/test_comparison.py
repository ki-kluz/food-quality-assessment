"""Сравнение в браузере с реальными результатами API."""

def scan(page, text):
    page.click("#bText")
    page.fill("#ta", text)
    page.click("#bEval")
    page.wait_for_selector("#result.on")


def test_compare_cancel(home):
    scan(home, "молоко")
    first = home.inner_text("#rf")
    home.click("#compareStart")
    home.click("#compareToggle")
    home.click("#cancelCompare")
    assert home.is_visible("#single") and home.inner_text("#rf") == first
    home.click("#bBackRes")
    assert home.input_value("#ta") == "молоко"


def test_compare_two_products(home):
    home.set_viewport_size({"width": 320, "height": 700})
    scan(home, "молоко")
    home.click("#compareStart")
    scan(home, "сахар")
    cols = home.locator("#pairContent .card:last-child .columns > div")
    assert cols.all_inner_texts() == ["Молоко", "Сахар"]
    assert home.eval_on_selector("#result", "el => el.scrollWidth <= el.clientWidth")
    home.click("#pair .pos .xr")
    assert home.is_visible("#pair .pos.open")
    home.click("#pairHome")
    assert home.is_visible("#home") and not home.is_visible("#compareToggle")
