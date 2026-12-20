import pytest
from support import srs


@srs("UI-008", "UI-043", "FR-086")
@pytest.mark.parametrize("count", [0, 1, 5, 6, 11])
def test_page_size(records, count):
    page = records(count)
    assert page.locator(".hi").count() == min(5, count)
    assert page.is_visible("#bMore") == (count > 5)


@srs("UI-045", "FR-080")
def test_initial_state(records):
    page = records(5)
    assert page.locator(".hi [aria-label=Развернуть]").count() == 5


@srs("FR-086", "FR-087")
def test_next_page(records):
    page = records(11)
    page.click("#bMore")
    page.wait_for_function("document.querySelectorAll('.hi').length>5")
    assert page.locator(".hi").count() == 10
    page.click("#bMore")
    page.wait_for_function("document.querySelectorAll('.hi').length===11")
    assert not page.is_visible("#bMore")


@srs("UI-042", "UI-044", "UI-046", "UI-047", "UI-048", "FR-081")
def test_expand(records):
    page = records(3)
    row = page.locator(".hi").nth(1)
    assert "Дата:" in row.inner_text()
    row.locator("[aria-label=Развернуть]").click()
    page.wait_for_function("document.querySelectorAll('.hi')[1].innerText.includes('Оценка')")
    assert "соль" in row.inner_text().lower()
    row.locator("[aria-label=Свернуть]").click()
    page.wait_for_function("!document.querySelectorAll('.hi')[1].innerText.includes('Оценка')")


@srs("UI-049", "FR-082", "FR-083")
def test_delete_one(records):
    page = records(2)
    page.locator(".hi [aria-label=Удалить]").first.click()
    page.wait_for_function("document.querySelectorAll('.hi').length===1")
    page.reload()
    page.click(".start")
    page.click("#toHist")
    page.wait_for_selector(".hi")
    assert page.locator(".hi").count() == 1


@srs("FR-084")
def test_clear_label(records):
    assert records(2).inner_text("#bClear").lower() == "очистить историю"


@srs("FR-085", "NFR-016")
def test_confirm_clear(records):
    page = records(2)
    page.click("#bClear")
    page.click("#aR button:first-child")
    assert page.locator(".hi").count() == 2
    page.click("#bClear")
    page.click("#aR button:last-child")
    page.wait_for_selector("#hl :text('Пока пусто')")


@srs("FR-080", "FR-086", "FR-087")
def test_history_beyond_first_fifty(records):
    page = records(51)
    for count in range(10, 51, 5):
        page.click("#bMore")
        page.wait_for_function("n => document.querySelectorAll('.hi').length === n", arg=count)
    page.click("#bMore")
    page.wait_for_function("document.querySelectorAll('.hi').length === 51")
    assert page.locator(".hi [aria-label=Развернуть]").count() == 51
    assert not page.is_visible("#bMore")
