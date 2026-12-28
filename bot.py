

import os
import re
import sqlite3
import logging

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters
)

# =========================
# CINEBOX SOZLAMALARI
# =========================

TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
CHANNEL_ID = os.getenv("CHANNEL_ID")
CHANNEL_URL = os.getenv("CHANNEL_URL")

PORT = int(os.getenv("PORT", "10000"))
BASE_URL = os.getenv("RENDER_EXTERNAL_URL")

DB_PATH = os.getenv("DATABASE_PATH", "cinebox.db")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

logger = logging.getLogger(__name__)


# =========================
# MA'LUMOTLAR BAZASI
# =========================

def init_db():
    with sqlite3.connect(DB_PATH) as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS movies (
                code TEXT PRIMARY KEY,
                file_id TEXT NOT NULL,
                media_type TEXT NOT NULL,
                caption TEXT
            )
        """)


def get_movie(code):
    with sqlite3.connect(DB_PATH) as con:
        return con.execute(
            "SELECT file_id, media_type, caption "
            "FROM movies WHERE code = ?",
            (code,)
        ).fetchone()


def save_movie(code, file_id, media_type, caption):
    with sqlite3.connect(DB_PATH) as con:
        con.execute(
            "INSERT INTO movies VALUES (?, ?, ?, ?)",
            (code, file_id, media_type, caption)
        )


def get_all_movies():
    with sqlite3.connect(DB_PATH) as con:
        return con.execute(
            "SELECT code FROM movies ORDER BY code"
        ).fetchall()


def remove_movie(code):
    with sqlite3.connect(DB_PATH) as con:
        result = con.execute(
            "DELETE FROM movies WHERE code = ?",
            (code,)
        )
        return result.rowcount > 0


# =========================
# OBUNANI TEKSHIRISH
# =========================

async def is_subscribed(user_id, context):
    try:
        member = await context.bot.get_chat_member(
            chat_id=CHANNEL_ID,
            user_id=user_id
        )

        if member.status == "restricted":
            return member.is_member

        return member.status in (
            "member",
            "administrator",
            "creator"
        )

    except Exception:
        logger.exception("Obuna tekshirishda xato")
        return False


async def ask_subscription(message):
    keyboard = [
        [
            InlineKeyboardButton(
                "📢 Kanalga obuna bo'lish",
                url=CHANNEL_URL
            )
        ],
        [
            InlineKeyboardButton(
                "✅ Obunani tekshirish",
                callback_data="check"
            )
        ]
    ]

    await message.reply_text(
        "🎬 CINEBOX BOTGA XUSH KELIBSIZ!\n\n"
        "Botdan foydalanish uchun kanalimizga obuna bo'ling.",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


# =========================
# START
# =========================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    if update.effective_user.id == ADMIN_ID:
        await update.message.reply_text(
            "👑 CINEBOX ADMIN PANEL\n\n"
            "🎬 Kino qo'shish: video yoki fayl yuboring.\n"
            "🔢 Keyin kino kodini kiriting.\n\n"
            "/list - Kinolar ro'yxati\n"
            "/delete KOD - Kinoni o'chirish\n"
            "/cancel - Amalni bekor qilish"
        )
        return

    await ask_subscription(update.message)


# =========================
# OBUNA TUGMASI
# =========================

async def check_subscription(update, context):

    query = update.callback_query
    await query.answer()

    if await is_subscribed(query.from_user.id, context):

        await query.edit_message_text(
            "✅ OBUNA TASDIQLANDI!\n\n"
            "Endi kino kodini yuboring.\n"
            "Masalan: 134"
        )

    else:
        await query.answer(
            "Avval kanalga obuna bo'ling!",
            show_alert=True
        )


# =========================
# ADMIN KINO YUBORADI
# =========================

async def receive_movie(update, context):

    if update.effective_user.id != ADMIN_ID:
        return

    message = update.message

    if message.video:
        file_id = message.video.file_id
        media_type = "video"
        caption = message.caption

    elif message.document:
        file_id = message.document.file_id
        media_type = "document"
        caption = message.caption

    else:
        await message.reply_text(
            "Video yoki kino faylini yuboring."
        )
        return

    context.user_data["pending_movie"] = {
        "file_id": file_id,
        "media_type": media_type,
        "caption": caption
    }

    await message.reply_text(
        "✅ Kino qabul qilindi!\n\n"
        "Endi kino uchun kod kiriting.\n"
        "Masalan: 134"
    )


# =========================
# KINO QIDIRISH VA SAQLASH
# =========================

async def handle_text(update, context):

    user_id = update.effective_user.id
    code = update.message.text.strip()

    # ADMIN KINO QO'SHAYOTGAN BO'LSA

    if user_id == ADMIN_ID:

        pending = context.user_data.get("pending_movie")

        if pending:

            if not re.fullmatch(r"[A-Za-z0-9_-]{1,30}", code):
                await update.message.reply_text(
                    "Kod 1-30 belgidan iborat bo'lsin."
                )
                return

            if get_movie(code):
                await update.message.reply_text(
                    "❌ Bu kod band. Boshqa kod kiriting."
                )
                return

            try:
                save_movie(
                    code,
                    pending["file_id"],
                    pending["media_type"],
                    pending["caption"]
                )

                context.user_data.pop("pending_movie", None)

                await update.message.reply_text(
                    "🎉 KINO SAQLANDI!\n\n"
                    f"🔢 Kino kodi: {code}"
                )

            except Exception:
                logger.exception("Kino saqlash xatosi")
                await update.message.reply_text(
                    "Kino saqlashda xatolik yuz berdi."
                )

            return

        await update.message.reply_text(
            "Kino qo'shish uchun avval video yuboring.\n"
            "/list - Kinolar ro'yxati"
        )
        return

    # FOYDALANUVCHI OBUNASI

    if not await is_subscribed(user_id, context):
        await ask_subscription(update.message)
        return

    # KINO QIDIRISH

    movie = get_movie(code)

    if not movie:
        await update.message.reply_text(
            "😕 Bunday kodli kino topilmadi."
        )
        return

    file_id, media_type, caption = movie

    if media_type == "video":

        await update.message.reply_video(
            video=file_id,
            caption=caption
        )

    else:

        await update.message.reply_document(
            document=file_id,
            caption=caption
        )


# =========================
# BEKOR QILISH
# =========================

async def cancel(update, context):

    if update.effective_user.id != ADMIN_ID:
        return

    context.user_data.pop("pending_movie", None)

    await update.message.reply_text(
        "❌ Kino qo'shish bekor qilindi."
    )


# =========================
# KINOLAR RO'YXATI
# =========================

async def movie_list(update, context):

    if update.effective_user.id != ADMIN_ID:
        return

    movies = get_all_movies()

    if not movies:
        await update.message.reply_text(
            "Hozircha kino yo'q."
        )
        return

    codes = "\n".join(row[0] for row in movies)

    await update.message.reply_text(
        f"🎬 Kinolar soni: {len(movies)}\n\n{codes}"
    )


# =========================
# KINONI O'CHIRISH
# =========================

async def delete_movie(update, context):

    if update.effective_user.id != ADMIN_ID:
        return

    if not context.args:
        await update.message.reply_text(
            "Ishlatish: /delete 134"
        )
        return

    code = context.args[0]

    if remove_movie(code):
        await update.message.reply_text(
            f"🗑 {code} kodi o'chirildi."
        )
    else:
        await update.message.reply_text(
            "Bunday kino kodi topilmadi."
        )


# =========================
# BOTNI ISHGA TUSHIRISH
# =========================

def main():

    if not TOKEN:
        raise ValueError("BOT_TOKEN kiritilmagan!")

    if not ADMIN_ID or not CHANNEL_ID or not CHANNEL_URL:
        raise ValueError("Admin yoki kanal sozlamalari yo'q!")

    if not BASE_URL:
        raise ValueError("RENDER_EXTERNAL_URL topilmadi!")

    init_db()

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CommandHandler("list", movie_list))
    app.add_handler(CommandHandler("delete", delete_movie))

    app.add_handler(
        CallbackQueryHandler(
            check_subscription,
            pattern="^check$"
        )
    )

    app.add_handler(
        MessageHandler(
            filters.VIDEO | filters.Document.ALL,
            receive_movie
        )
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_text
        )
    )

    logger.info("CineBoxBot webhook orqali ishga tushmoqda!")

    app.run_webhook(
        listen="0.0.0.0",
        port=PORT,
        url_path="webhook",
        webhook_url=f"{BASE_URL}/webhook"
    )


if __name__ == "__main__":
    main()
