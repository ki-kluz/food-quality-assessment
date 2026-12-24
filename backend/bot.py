import asyncio, os
from aiogram import Bot, Dispatcher, types
from aiogram.filters import CommandStart, Command
from app.config import BOT_TOKEN, ADMIN_IDS, DEV_MODE
from urllib.parse import urljoin

dp = Dispatcher()

def webapp_url() -> str:
    try:
        for line in open("/srv/.env", encoding="utf-8"):
            if line.startswith("WEBAPP_URL="):
                return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return os.environ.get("WEBAPP_URL", "")

def menu() -> types.MenuButtonWebApp:
    return types.MenuButtonWebApp(text="FoodQA", web_app=types.WebAppInfo(url=webapp_url()))

def buttons(uid: int, admin_only=False):
    rows = []
    if not admin_only:
        rows.append([types.InlineKeyboardButton(text="Открыть FoodQA", web_app=types.WebAppInfo(url=webapp_url()))])
    if uid in ADMIN_IDS:
        rows.append([types.InlineKeyboardButton(text="Панель администратора",
                     web_app=types.WebAppInfo(url=urljoin(webapp_url(), "/admin.html")))])
    return types.InlineKeyboardMarkup(inline_keyboard=rows)


@dp.message(Command("admin"))
async def admin(m: types.Message):
    if m.chat.type != "private" or not m.from_user or m.from_user.id not in ADMIN_IDS:
        return await m.answer("Панель доступна только администраторам в личном чате с ботом.")
    await m.answer("Управление FoodQA", reply_markup=buttons(m.from_user.id, True))


@dp.message(CommandStart())
async def start(m: types.Message, bot: Bot):
    if m.chat.type != "private" or not m.from_user:
        return await m.answer("Откройте FoodQA в личном чате с ботом.")
    await bot.set_chat_menu_button(chat_id=m.chat.id, menu_button=menu())   # подтянет свежий адрес
    await m.answer("FoodQA оценивает состав продукта от 0 до 100.\n"
                   "Выберите режим запуска.", reply_markup=buttons(m.from_user.id))

async def main():
    if DEV_MODE or not webapp_url().startswith("https://") or not BOT_TOKEN:
        raise RuntimeError("Для Telegram нужны DEV_MODE=false, BOT_TOKEN и HTTPS-адрес WEBAPP_URL")
    bot = Bot(BOT_TOKEN)
    await bot.set_chat_menu_button(menu_button=menu())
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
