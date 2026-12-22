import asyncio
from aiogram import Bot, Dispatcher, types
from aiogram.filters import CommandStart
from app.config import BOT_TOKEN, WEBAPP_URL

dp = Dispatcher()

def menu() -> types.MenuButtonWebApp:
    return types.MenuButtonWebApp(text="FoodQA", web_app=types.WebAppInfo(url=WEBAPP_URL))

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
