"""Мобильная панель с настоящим API и временной БД."""
import pytest
from playwright.sync_api import expect

from support import API, user


@pytest.fixture
def panel(page, origin):
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(origin + "/admin.html?dev=42")
    expect(page.locator(".counts")).to_be_visible()
    return page


def action(page, name):
    return page.locator(f'[data-act="{name}"]')


@pytest.mark.srs("FR-088")
def test_admin_screen_denies_user(page, origin, uid):
    page.goto(origin + f"/admin.html?dev={uid}")
    expect(page.locator("#view")).to_have_text("Нет доступа")
    expect(page.locator("nav")).to_be_hidden()
    expect(page.locator(".counts, #table")).to_have_count(0)


def test_admin_screen_periods_on_narrow_phone(panel):
    panel.set_viewport_size({"width": 320, "height": 650})
    for i, unit in enumerate(("часам", "дням", "месяцам")):
        tab = action(panel, "period").nth(i)
        tab.click()
        expect(tab).to_have_attribute("aria-pressed", "true")
        expect(panel.locator(".stats .panel h3")).to_have_text("Оценки по " + unit)
        bars = panel.locator(".bars button, .bars .empty-bar").count()
        if i < 2:
            assert bars == (24, 30)[i]
        else:
            assert bars >= 1
        assert panel.locator("main").evaluate("el => el.scrollWidth <= el.clientWidth")


@pytest.mark.parametrize("range_mode", [False, True], ids=["exact", "range"])
def test_admin_screen_filters_and_reset(panel, range_mode):
    action(panel, "list").click()
    panel.fill("#query", "Е211")
    action(panel, "filter").click()
    panel.fill("#catSearch", "консерванты")
    panel.locator(".choices input").check()
    if range_mode:
        action(panel, "range").nth(1).click()
        panel.fill("#hi", "12")
        panel.fill("#lo", "13")
        action(panel, "apply").click()
        expect(panel.locator(".error")).to_contain_text("больше")
    panel.fill("#lo", "6" if range_mode else "12")
    action(panel, "apply").click()
    row = action(panel, "edit")
    expect(row).to_have_count(1)
    expect(row).to_contain_text("E211")
    panel.fill("#query", "молоко")
    expect(panel.locator(".empty")).to_contain_text("Ничего не найдено")
    action(panel, "reset").click()
    expect(panel.locator("#query")).to_have_value("")
    expect(panel.locator("#total")).to_contain_text("Всего")
    expect(action(panel, "filter")).not_to_have_class("action primary")


@pytest.mark.srs("FR-096", "FR-097")
def test_admin_screen_category_save_and_reload(panel):
    action(panel, "list").click()
    action(panel, "categories").click()
    action(panel, "newCat").click()
    panel.fill("#name", "Учебная группа")
    panel.fill("#weight", "101")
    action(panel, "saveCat").click()
    expect(panel.locator(".error")).to_contain_text("100")
    panel.fill("#weight", "75")
    action(panel, "saveCat").click()
    expect(panel.locator("dialog")).to_be_hidden()
    row = action(panel, "editCat").filter(has_text="Учебная группа")
    expect(row.locator("b")).to_have_text("75")
    row.click()
    panel.fill("#weight", "55")
    action(panel, "saveCat").click()
    expect(panel.locator("dialog")).to_be_hidden()
    expect(row.locator("b")).to_have_text("55")
    panel.reload()
    action(panel, "list").click()
    action(panel, "categories").click()
    panel.fill("#catQuery", "учебная группа")
    expect(row.locator("b")).to_have_text("55")


def save_ingredient(panel):
    # При отдельном запуске UI первый запрос загружает модель синонимов.
    # Сетевое ожидание и проверка реакции интерфейса имеют разные пределы.
    with panel.expect_response(
        lambda r: r.request.method == "POST" and r.url.endswith(API + "admin/ingredient"),
        timeout=60_000,
    ) as pending:
        action(panel, "save").click()
    response = pending.value
    assert response.ok, f"POST /admin/ingredient: HTTP {response.status} {response.text()}"
    expect(panel.locator("dialog")).to_be_hidden()


def test_admin_screen_create_edit_and_bulk_remove(panel):
    action(panel, "list").click()
    for name in ("Пробник ванильный", "Пробник лимонный"):
        action(panel, "add").click()
        panel.fill("#name", name)
        action(panel, "pick").click()
        panel.fill("#catSearch", "молочные")
        panel.locator(".choices input").check()
        action(panel, "done").click()
        panel.fill("#penalty", "7")
        save_ingredient(panel)
    panel.fill("#query", "Пробник")
    rows = action(panel, "edit")
    expect(rows).to_have_count(2)
    rows.first.click()
    panel.fill("#penalty", "14")
    save_ingredient(panel)
    expect(rows.first.locator("b").last).to_have_text("14")
    action(panel, "delete").click()
    rows.first.click()
    rows.last.click()
    action(panel, "delete").click()
    expect(panel.locator(".confirm")).to_contain_text("Выбрано записей · 2")
    action(panel, "close").click()
    expect(rows).to_have_count(2)
    action(panel, "delete").click()
    action(panel, "remove").click()
    expect(panel.locator(".empty")).to_be_visible()
    panel.reload()
    action(panel, "list").click()
    panel.fill("#query", "Пробник")
    expect(panel.locator(".empty")).to_be_visible()


def test_admin_screen_block_and_restore(panel, origin, uid):
    me = origin + API + "me"
    assert panel.request.get(me, headers=user(uid)).ok
    action(panel, "users").click()
    panel.fill("#userQuery", str(uid))
    expect(panel.locator(".account")).to_have_count(1)
    action(panel, "block").click()
    action(panel, "close").click()
    assert panel.request.get(me, headers=user(uid)).ok
    action(panel, "block").click()
    action(panel, "toggleBlock").click()
    expect(panel.locator(".blocked")).to_be_visible()
    assert panel.request.get(me, headers=user(uid)).status == 403
    action(panel, "block").click()
    action(panel, "toggleBlock").click()
    expect(panel.locator(".person")).to_contain_text("Активен")
    assert panel.request.get(me, headers=user(uid)).ok
    panel.fill("#userQuery", "42")
    own = panel.locator(".account").filter(has_text="Ваша учётная запись")
    expect(own).to_have_count(1)
    expect(own.locator("button")).to_have_count(0)


def test_ingredient_links(panel):
    action(panel, "list").click()
    action(panel, "add").click()
    panel.fill("#name", "Черновик")
    action(panel, "resetForm").click()
    expect(panel.locator("#name")).to_have_value("")
    action(panel, "close").click()
    panel.fill("#query", "E211")
    action(panel, "edit").first.click()
    action(panel, "pick").click()
    for index, word in [(1, "Молоко"), (2, "Лактоза")]:
        action(panel, "group").nth(index).click()
        panel.fill("#catSearch", word)
        panel.locator(".choices input").check()
        panel.fill("#catSearch", "другой")
        expect(panel.locator("#selectedCount")).to_have_text("Выбрано · 1")
    action(panel, "group").nth(1).click()
    expect(panel.locator("#catSearch")).to_have_value("другой")
    panel.fill("#catSearch", "Молоко")
    expect(panel.locator(".choices input")).to_be_checked()
    panel.route("**/admin/ingredient", lambda r: r.fulfill(status=503, json={"detail": "Сбой"}))
    action(panel, "save").click()
    expect(panel.locator(".error")).not_to_be_empty()
    expect(panel.locator(".choices input")).to_be_checked()
    panel.unroute("**/admin/ingredient")
    action(panel, "resetForm").click()
    action(panel, "group").nth(1).click()
    expect(panel.locator(".pick")).to_have_text("Выберите аллергены")
    action(panel, "close").click()
