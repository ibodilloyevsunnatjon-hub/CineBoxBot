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

# SOZLAMALAR
TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
CHANNEL_ID = os.getenv("CHANNEL_ID")
CHANNEL_URL = os.getenv("CHANNEL_URL")
DB_PATH = os.getenv("DATABASE_PATH", "cinebox.db")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# BAZANI YARATISH
def init_db():
    folder = os.path.dirname(DB_PATH)
    if folder:
        os.makedirs(folder, exist_ok=True)

    with sqlite3.connect(DB_PATH) as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS movies (
                code TEXT PRIMARY KEY,
                file_id TEXT NOT NULL,
                media_type TEXT NOT NULL,
                caption TEXT
            )
        """)


def save_movie(code, file_id, media_type, caption):
    with sqlite3.connect(DB_PATH) as con:
        con.execute(
            "INSERT INTO movies VALUES (?, ?, ?, ?)",
            (code, file_id, media_type, caption)
        )


def get_movie(code):
    with sqlite3.connect(DB_PATH) as con:
        return con.execute(
            "SELECT file_id, media_type, caption FROM movies WHERE code = ?",
            (code,)
        ).fetchone()


# OBUNANI TEKSHIRISH
async def is_subscribed(user_id, context):
    try:
        member = await context.bot.get_chat_member(
            chat_id=CHANNEL_ID,
            user_id=user_id
        )

        if member.status == "restricted":
            return getattr(member, "is_member", False)

        return member.status in (
            "member", "administrator", "creator"
        )

    except Exception as error:
        logger.warning("Obuna tekshirish xatosi: %s", error)
        return False


async def ask_subscription(message):
    buttons = [
        [InlineKeyboardButton(
            "📢 Kanalga obuna bo‘lish",
            url=CHANNEL_URL
        )],
        [InlineKeyboardButton(
            "✅ Obunani tekshirish",
            callback_data="check"
        )]
    ]

    await message.reply_text(
        "🎬 CINEBOX BOT\n\n"
        "Botdan foydalanish uchun kanalimizga obuna bo‘ling!",
        reply_markup=InlineKeyboardMarkup(buttons)
    )


# START
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id

    if user_id == ADMIN_ID:
        await update.message.reply_text(
            "👑 CINEBOX ADMIN PANEL\n\n"
            "Kino qo‘shish uchun menga video yoki fayl yuboring.\n"
            "Keyin kino kodini so‘rayman.\n\n"
            "/list — kinolar ro‘yxati\n"
            "/cancel — qo‘shishni bekor qilish\n"
            "/delete KOD — kinoni o‘chirish"
        )
        return

    await ask_subscription(update.message)


# OBUNANI QAYTA TEKSHIRISH
async def check_subscription(update, context):
    query = update.callback_query
    await query.answer()

    if await is_subscribed(query.from_user.id, context):
        await query.edit_message_text(
            "✅ Obuna tasdiqlandi!\n\n"
            "Endi kino kodini yuboring. Masalan: 134"
        )
    else:
        await query.answer(
            "Avval kanalga obuna bo‘ling!",
            show_alert=True
        )


# ADMIN KINO YUBORADI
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
        await message.reply_text("Video yoki fayl yuboring.")
        return

    context.user_data["pending_movie"] = {
        "file_id": file_id,
        "media_type": media_type,
        "caption": caption
    }

    await message.reply_text(
        "✅ Kino qabul qilindi!\n\n"
        "Endi unga istalgan kodni kiriting.\n"
        "Masalan: 134"
    )


# KINO KODINI QABUL QILISH VA QIDIRISH
async def handle_text(update, context):
    user_id = update.effective_user.id
    code = update.message.text.strip()

    # ADMIN KINO QO‘SHAYOTGAN BO‘LSA
    if user_id == ADMIN_ID:
        pending = context.user_data.get("pending_movie")

        if not pending:
            await update.message.reply_text(
                "Avval kino videosini yoki faylini yuboring."
            )
            return

        if not re.fullmatch(r"[A-Za-z0-9_-]{1,30}", code):
            await update.message.reply_text(
                "Kod 1–30 belgidan iborat bo‘lsin. "
                "Faqat harf, raqam, _ yoki - ishlating."
            )
            return

        if get_movie(code):
            await update.message.reply_text(
                "❌ Bu kod avval ishlatilgan. Boshqa kod kiriting."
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
                f"🎉 Kino muvaffaqiyatli saqlandi!\n\n"
                f"🔢 Kino kodi: {code}"
            )

        except Exception:
            logger.exception("Kino saqlashda xatolik")
            await update.message.reply_text(
                "Kino saqlanmadi. Qayta urinib ko‘ring."
            )

        return

    # FOYDALANUVCHI OBUNASINI TEKSHIRISH
    if not await is_subscribed(user_id, context):
        await ask_subscription(update.message)
        return

    # KINO QIDIRISH
    movie = get_movie(code)

    if not movie:
        await update.message.reply_text(
            "😕 Bu kod bo‘yicha kino topilmadi."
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


# KINO QO‘SHISHNI BEKOR QILISH
async def cancel(update, context):
    if update.effective_user.id != ADMIN_ID:
        return

    context.user_data.pop("pending_movie", None)
    await update.message.reply_text("❌ Kino qo‘shish bekor qilindi.")


# KINOLAR RO‘YXATI
async def movie_list(update, context):
    if update.effective_user.id != ADMIN_ID:
        return

    with sqlite3.connect(DB_PATH) as con:
        rows = con.execute(
            "SELECT code FROM movies ORDER BY code"
        ).fetchall()

    if not rows:
        await update.message.reply_text("Hali kino qo‘shilmagan.")
        return

    codes = "\n".join(row[0] for row in rows)
    await update.message.reply_text(
        f"🎬 Kinolar soni: {len(rows)}\n\n{codes}"
    )


# KINONI O‘CHIRISH
async def delete_movie(update, context):
    if update.effective_user.id != ADMIN_ID:
        return

    if not context.args:
        await update.message.reply_text(
            "Ishlatish: /delete 134"
        )
        return

    code = context.args[0]

    with sqlite3.connect(DB_PATH) as con:
        result = con.execute(
            "DELETE FROM movies WHERE code = ?",
            (code,)
        )

    if result.rowcount:
        await update.message.reply_text(
            f"🗑 {code} kodi bilan kino o‘chirildi."
        )
    else:
        await update.message.reply_text("Bunday kod topilmadi.")


# BOTNI ISHGA TUSHIRISH
def main():
    if not TOKEN or not CHANNEL_ID or not CHANNEL_URL or not ADMIN_ID:
        raise ValueError("Bot sozlamalari to‘liq kiritilmagan!")

    init_db()

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CommandHandler("list", movie_list))
    app.add_handler(CommandHandler("delete", delete_movie))

    app.add_handler(
        CallbackQueryHandler(check_subscription, pattern="^check$")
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

    print("🎬 CineBoxBot ishga tushdi!")
    app.run_polling()


if __name__ == "__main__":
    main()
