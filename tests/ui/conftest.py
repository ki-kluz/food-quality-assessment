"""Локальный Chromium и тот же FastAPI. Без исходящих запросов браузера."""

import os
import socket
import threading
import time
from pathlib import Path

import pytest
from support import user


@pytest.fixture(scope="package")
def origin(isolated):
    import uvicorn
    from app.main import app

    previous = getattr(app.state, "pool", None)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        worker = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            for _ in range(300):
                if server.started or not worker.is_alive():
                    break
                time.sleep(0.05)
            assert server.started, "Локальный сервер не запустился"
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            server.should_exit = True
            worker.join(timeout=15)
            app.state.pool = previous


@pytest.fixture(scope="package")
def browser(origin):
    from playwright.sync_api import sync_playwright

    chrome = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    path = os.getenv("CHROME_BIN", str(chrome) if chrome.is_file() else None)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=path, headless=True)
        try:
            yield browser
        finally:
            browser.close()


@pytest.fixture
def page(browser, origin, uid):
    p = browser.new_page(viewport={"width": 420, "height": 850}, locale="ru-RU")
    try:
        p.set_default_timeout(6000)
        p.route("**/*", lambda r: r.continue_() if r.request.url.startswith(origin + "/") else r.abort())
        p.goto(origin + f"/?dev={uid}")
        yield p
    finally:
        p.context.close()


@pytest.fixture
def home(page):
    page.click(".start")
    page.wait_for_selector("#home.on")
    return page


@pytest.fixture
def result(home):
    from support import M

    home.click("#bText")
    home.fill("#ta", M)
    home.click("#bEval")
    home.wait_for_selector("#result.on")
    return home


@pytest.fixture
def records(home, origin, uid):
    def fill(n):
        for i in range(n):
            r = home.request.post(
                origin + "/api/v1/scans/text",
                headers=user(uid),
                data={"text": "соль" if i % 2 else "молоко"},
            )
            assert r.status == 200
        home.click("#toHist")
        home.wait_for_selector(".hi" if n else "#hl .card")
        return home

    return fill
