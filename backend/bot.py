import asyncio, os
from aiogram import Bot, Dispatcher, types
from aiogram.filters import CommandStart
from app.config import BOT_TOKEN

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

@dp.message(CommandStart())
async def start(m: types.Message, bot: Bot):
    await bot.set_chat_menu_button(chat_id=m.chat.id, menu_button=menu())   # подтянет свежий адрес
    await m.answer("FoodQA оценивает состав продукта от 0 до 100.\n"
                   "Нажмите синюю кнопку «FoodQA» слева от поля ввода.")

async def main():
    bot = Bot(BOT_TOKEN)
    await bot.set_chat_menu_button(menu_button=menu())
    await dp.start_polling(bot)

asyncio.run(main())