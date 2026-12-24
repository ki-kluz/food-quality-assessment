import asyncio, os, asyncpg, logging
from app.auth import is_admin
from app.config import DATABASE_URL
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

async def has_panel(uid):
    if uid in ADMIN_IDS:
        return True
    try:
        db = await asyncpg.connect(DATABASE_URL, timeout=4, command_timeout=4)
        try:
            return await is_admin(db, uid)
        finally:
            await db.close()
    except (OSError, asyncpg.PostgresError, asyncio.TimeoutError):
        logging.warning("Не удалось проверить роль пользователя")
        return False


def buttons(uid: int, admin_only=False, *, assigned=False):
    row = []
    if not admin_only:
        row.append(types.InlineKeyboardButton(text="Открыть FoodQA", web_app=types.WebAppInfo(url=webapp_url())))
    if assigned or uid in ADMIN_IDS:
        row.append(types.InlineKeyboardButton(text="Панель администратора",
                     web_app=types.WebAppInfo(url=urljoin(webapp_url(), "/admin.html"))))
    return types.InlineKeyboardMarkup(inline_keyboard=[[button] for button in row])


@dp.message(Command("admin", "adm"))
async def admin(m: types.Message):
    if m.chat.type != "private" or not m.from_user or not await has_panel(m.from_user.id):
        return await m.answer("Панель доступна только администраторам в личном чате с ботом.")
    await m.answer("Управление FoodQA", reply_markup=buttons(m.from_user.id, True, assigned=True))


@dp.message(CommandStart())
async def start(m: types.Message, bot: Bot):
    if m.chat.type != "private" or not m.from_user:
        return await m.answer("Откройте FoodQA в личном чате с ботом.")
    await bot.set_chat_menu_button(chat_id=m.chat.id, menu_button=menu())   # подтянет свежий адрес
    await m.answer("FoodQA оценивает состав продукта от 0 до 100.\n"
                   "Выберите режим запуска.", reply_markup=buttons(m.from_user.id, assigned=await has_panel(m.from_user.id)))

async def main():
    if DEV_MODE or not webapp_url().startswith("https://") or not BOT_TOKEN:
        raise RuntimeError("Для Telegram нужны DEV_MODE=false, BOT_TOKEN и HTTPS-адрес WEBAPP_URL")
    bot = Bot(BOT_TOKEN)
    await bot.set_chat_menu_button(menu_button=menu())
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
