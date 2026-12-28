from playwright.sync_api import expect
from support import API, user
from .test_comparison import scan


def profile(page):
    page.click("#bProfile")
    expect(page.locator(".preference")).to_have_count(3)
    return page.locator(".preference")


def select(page, index, text):
    group = page.locator(".preference").nth(index)
    group.locator("summary").click()
    group.locator("input[type=search]").fill(text)
    group.locator("label").first.click()
    return group


def test_profile_editor(home, uid, origin):
    home.set_viewport_size({"width": 390, "height": 844})
    errors = []
    home.on("pageerror", lambda e: errors.append(str(e)))
    groups = profile(home)
    expect(home.locator("#summary")).to_contain_text("Оценок пока нет")
    for i in [0, 1, 2, 0, 2, 1, 0]:
        groups.nth(i).locator("summary").click()
        expect(groups.nth(i).locator(".apply")).to_be_visible()
    groups.first.locator("summary").click()
    select(home, 0, "Молоко")
    select(home, 1, "Лактоза")
    group = select(home, 2, "бензоат натрия")
    group.locator("input[type=search]").fill("Е-211")
    expect(group.locator("input[type=checkbox]").first).to_be_checked()
    for period in ("day", "month", "all", "day", "all", "month"):
        home.click(f'[data-period="{period}"]')
        expect(home.locator("#summary")).to_contain_text("Оценок пока нет")
    home.route("**/profile", lambda r: r.fulfill(status=503))
    group.locator(".apply").click()
    expect(group.locator("[role=alert]")).to_contain_text("Не удалось сохранить")
    home.unroute("**/profile")
    group.locator(".apply").click()
    expect(home.locator(".preference[open]")).to_have_count(0)
    home.click("#closeProfile")
    home.set_viewport_size({"width": 320, "height": 480})
    profile(home)
    expect(home.locator("summary b")).to_have_text(["1", "1", "1"])
    groups.nth(1).locator("summary").click()
    groups.nth(1).locator(".reset").click()
    expect(home.locator("summary b")).to_have_text(["1", "0", "1"])
    assert home.locator("#profile .sc").evaluate("el=>el.scrollWidth<=el.clientWidth")
    home.click("#closeProfile")
    assert all(home.request.get(origin + API + "profile", headers=user(uid)).json()["selected"].values())
    assert not errors


def configure(page):
    profile(page)
    select(page, 0, "Молоко")
    select(page, 1, "Лактоза")
    select(page, 2, "Е211").locator(".apply").click()
    expect(page.locator("details[open]")).to_have_count(0)
    page.click("#closeProfile")


def test_profile_history(home):
    configure(home)
    scan(home, "молоко, соль")
    card = home.locator("#single .matches")
    expect(card).to_contain_text("Аллерген — молоко")
    card.locator(".xr").click()
    expect(card.get_by_text("Ограничение — лактоза")).to_be_visible()
    home.click("#bHow")
    expect(home.locator("#mHow")).to_contain_text("не меняют балл")
    home.click("#mHow .sx")
    expect(card.get_by_text("Ограничение — лактоза")).to_be_visible()
    home.click("#single [data-go=home]")
    home.click("#toHist")
    expect(home.get_by_alt_text("Есть совпадения с профилем")).to_be_visible()
    expect(home.locator(".historyMatches")).to_contain_text("Найдено компонентов: 1")
    home.click(".hi .sm")
    expect(card).to_be_visible()
    home.click("#compareStart")
    home.click("#toHist")
    home.click(".hi .sm")
    expect(home.locator(".verdict")).to_have_text("Совпадений поровну")
    home.click("#pairHome")
    home.click("#toHist")
    expect(home.locator(".hi")).to_have_count(1)


def test_profile_comparison(home):
    scan(home, "молоко")
    score = home.inner_text("#rs")
    home.click("#compareStart")
    configure(home)
    expect(home.locator("#compareToggle")).to_be_visible()
    scan(home, "молоко, E211")
    expect(home.locator(".verdict")).to_contain_text("№1")
    expect(home.locator(".pairScores")).to_contain_text(score)
    home.click("#pair .matches .xr")
    expect(home.locator(".verdict")).to_be_visible()
    home.locator(".removeProduct").first.click()
    scan(home, "молоко")
    expect(home.locator(".verdict")).to_contain_text("№2")
    home.click("#bBackRes")
    scan(home, "абракадабра")
    expect(home.locator("#pair .matches")).to_contain_text("Проверить состав не удалось")
    expect(home.locator(".pairHeading")).to_have_count(2)
    expect(home.locator(".verdict")).to_have_count(0)


def test_profile_network(home):
    configure(home)
    home.route("**/scans/*/matches", lambda r: r.abort())
    scan(home, "молоко")
    expect(home.locator("#single .matches")).to_contain_text("недоступны")
    expect(home.locator("#rs")).to_have_text("100/100")
    home.unroute("**/scans/*/matches")
    home.click("#compareStart")
    scan(home, "соль")
    expect(home.locator(".verdict")).to_contain_text("№2")
    home.click("#bBackRes")
    home.route("**/scans/*/matches", lambda r: r.abort(), times=1)
    scan(home, "соль")
    expect(home.locator("#pair .matches")).to_contain_text("недоступны")
    expect(home.locator(".pairHeading")).to_have_count(2)
    expect(home.locator(".verdict")).to_have_count(0)


def test_profile_late_result(home):
    configure(home)
    pending = []
    home.route("**/scans/*/matches", lambda route: pending.append(route), times=1)
    scan(home, "молоко")
    expect(home.locator("#single .matches")).to_contain_text("Проверяем")
    home.click("#single [data-go=home]")
    scan(home, "соль")
    card = home.locator("#single .matches")
    expect(card).to_contain_text("Совпадений не найдено")
    with home.expect_response("**/scans/*/matches"):
        pending[0].continue_()
    expect(card).to_have_text("Совпадения с профилемСовпадений не найдено")


def test_long_profile(home):
    home.set_viewport_size({"width": 320, "height": 460})

    def long_labels(route):
        response = route.fetch()
        data = response.json()
        data["user"] = {"first_name": "А" * 100}
        data["unwanted"][0]["name"] = "Б" * 200
        route.fulfill(response=response, json=data)

    home.route("**/profile", long_labels)
    group = profile(home).last
    group.locator("summary").click()
    boxes = group.locator("input[type=checkbox]")
    for n in range(22):
        if n in (0, 1, 2, 5, 11, 21):
            expect(group.locator("summary b")).to_have_text(str(n))
            assert home.locator("#profile .sc").evaluate("el=>el.scrollWidth<=el.clientWidth")
        if n < 21:
            boxes.nth(n).check()
    group.locator(".reset").click()
    expect(group.locator("summary b")).to_have_text("0")
