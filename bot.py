"""
KinoAgent — Tayyor Telegram KinoBot (aiogram 3)
Ishga tushirish:
  pip install aiogram aiohttp
  export BOT_TOKEN="sizning_botfather_tokeningiz"
  export KINOAGENT_API="http://localhost:3000"
  python bot.py
"""
import asyncio
import os
import re
import aiohttp
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart, CommandObject
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
CHANNEL_USERNAME = "@uzcinebox"
BOT_USERNAME = "UzCineBox_bot"
KINOAGENT_API = os.getenv("KINOAGENT_API", "http://localhost:3000").rstrip("/")

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN muhit o'zgaruvchisini kiriting!")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

CODE_RE = re.compile(r"^(?:kod|code|#)?\s*:?\s*([A-Za-z]{0,6}\d{1,8})$", re.IGNORECASE)


async def fetch_movie_by_code(code: str):
    async with aiohttp.ClientSession() as session:
        async with session.get(f"{KINOAGENT_API}/api/state", timeout=10) as resp:
            if resp.status != 200:
                return None
            data = await resp.json()
            for movie in data.get("movies", []):
                if movie.get("code", "").upper() == code.upper():
                    return movie
    return None


async def send_movie(message: Message, code: str):
    movie = await fetch_movie_by_code(code)
    if not movie:
        await message.answer(
            f"❌ <b>{code}</b> kodli kino bazada topilmadi.\n"
            f"Yangi kodlarni kanalimizdan oling: {CHANNEL_USERNAME}",
            parse_mode="HTML",
        )
        return

    caption = (
        f"🎬 <b>{movie['title']}</b> ({movie['year']})\n"
        f"⭐️ Reyting: {movie['rating']}/10\n"
        f"🎭 Janr: {', '.join(movie.get('genres', []))}\n"
        f"🔢 Kod: <code>{movie['code']}</code>\n\n"
        f"{movie['shortDescription']}"
    )

    buttons = []
    if movie.get("trailerUrl"):
        buttons.append([InlineKeyboardButton(text="▶️ Treylerni ko'rish", url=movie["trailerUrl"])])
    buttons.append([InlineKeyboardButton(text="📢 Kanalga o'tish", url=f"https://t.me/{CHANNEL_USERNAME.lstrip('@')}")])
    markup = InlineKeyboardMarkup(inline_keyboard=buttons)

    if movie.get("telegramFileId"):
        await message.answer_video(
            video=movie["telegramFileId"],
            caption=caption,
            reply_markup=markup,
            parse_mode="HTML",
        )
    else:
        await message.answer(caption, reply_markup=markup, parse_mode="HTML")


@dp.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject):
    if command.args:
        await send_movie(message, command.args.strip().upper())
        return

    await message.answer(
        "Assalomu alaykum! 🎬\n"
        "Kinoni olish uchun uning kodini yuboring (masalan: <code>101</code>).\n"
        f"Kino kodlari kanalimizda: {CHANNEL_USERNAME}",
        parse_mode="HTML",
    )


@dp.message(F.text)
async def handle_code(message: Message):
    match = CODE_RE.match((message.text or "").strip())
    if not match:
        await message.answer("Kino kodini raqam ko'rinishida yuboring, masalan: <code>101</code>", parse_mode="HTML")
        return
    await send_movie(message, match.group(1).upper())


async def main():
    print(f"@{BOT_USERNAME} ishga tushdi!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
