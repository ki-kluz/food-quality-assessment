"""Проверки команд Telegram без сети, токена и базы данных."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import bot

URL = "https://foodqa.example.test/"


@pytest.fixture(autouse=True)
def config(monkeypatch):
    monkeypatch.setattr(bot, "ADMIN_IDS", {42, 84})
    monkeypatch.setattr(bot.asyncpg, "connect", AsyncMock(side_effect=OSError))
    monkeypatch.setattr(bot, "webapp_url", lambda: URL)


def message(uid, chat="private"):
    return SimpleNamespace(
        chat=SimpleNamespace(type=chat, id=uid),
        from_user=SimpleNamespace(id=uid) if uid else None,
        answer=AsyncMock(),
    )


def links(msg):
    msg.answer.assert_awaited_once()
    keyboard = msg.answer.await_args.kwargs["reply_markup"]
    return [(btn.text, btn.web_app.url) for row in keyboard.inline_keyboard for btn in row]


@pytest.mark.srs("FR-088")
@pytest.mark.parametrize("uid", [42, 84, 99])
def test_start_shows_buttons_for_role(uid):
    msg = message(uid)
    telegram = AsyncMock()
    asyncio.run(bot.start(msg, telegram))
    expected = [("Открыть FoodQA", URL)]
    if uid in (42, 84):
        expected.append(("Панель администратора", URL + "admin.html"))
    assert links(msg) == expected
    telegram.set_chat_menu_button.assert_awaited_once()
    assert telegram.set_chat_menu_button.await_args.kwargs["chat_id"] == uid


@pytest.mark.srs("FR-088")
def test_admin_command_opens_only_panel():
    msg = message(42)
    asyncio.run(bot.admin(msg))
    assert links(msg) == [("Панель администратора", URL + "admin.html")]


@pytest.mark.srs("FR-088")
@pytest.mark.parametrize("uid,chat", [(99, "private"), (42, "group"), (None, "private")])
def test_admin_command_rejects_unauthorized_context(uid, chat):
    msg = message(uid, chat)
    asyncio.run(bot.admin(msg))
    msg.answer.assert_awaited_once()
    assert "reply_markup" not in msg.answer.await_args.kwargs
    assert "только администраторам" in msg.answer.await_args.args[0]


def test_bot_refuses_dev_mode(monkeypatch):
    monkeypatch.setattr(bot, "DEV_MODE", True)
    monkeypatch.setattr(bot, "BOT_TOKEN", "test-token")
    polling = AsyncMock()
    monkeypatch.setattr(bot.dp, "start_polling", polling)
    with pytest.raises(RuntimeError, match="DEV_MODE=false"):
        asyncio.run(bot.main())
    polling.assert_not_awaited()
