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
