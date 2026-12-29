import logging
import os
import sqlite3
from datetime import datetime, timezone

from telegram import (
    Update,
    ReplyKeyboardMarkup,
    KeyboardButton,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
)
from telegram.error import TelegramError
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# ================= CINEBOXBOT SOZLAMALARI =================

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID_RAW = os.getenv("ADMIN_ID", "").strip()
CHANNEL_ID_DEFAULT = os.getenv("CHANNEL_ID", "").strip()
CHANNEL_URL_DEFAULT = os.getenv("CHANNEL_URL", "").strip()

PORT = int(os.getenv("PORT", "10000"))
BASE_URL = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
WEBHOOK_PATH = "cinebox-webhook"
DB_PATH = os.getenv("DATABASE_PATH", "cinebox.db")

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN kiritilmagan!")

if not ADMIN_ID_RAW.isdigit():
    raise RuntimeError("ADMIN_ID noto'g'ri!")

OWNER_ID = int(ADMIN_ID_RAW)
application = None


# ================= MA'LUMOTLAR BAZASI =================

def db_connect():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def db_init():
    with db_connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                first_name TEXT,
                username TEXT,
                created_at TEXT
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS movies (
                code TEXT PRIMARY KEY,
                file_id TEXT NOT NULL,
                media_type TEXT NOT NULL,
                caption TEXT,
                uploaded_by INTEGER,
                created_at TEXT
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS admins (
                user_id INTEGER PRIMARY KEY,
                added_by INTEGER,
                created_at TEXT
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)

        conn.execute(
            """INSERT OR IGNORE INTO admins
            (user_id, added_by, created_at)
            VALUES (?, ?, ?)""",
            (OWNER_ID, OWNER_ID, datetime.now(timezone.utc).isoformat()),
        )

        if CHANNEL_ID_DEFAULT:
            conn.execute(
                "INSERT OR IGNORE INTO settings VALUES (?, ?)",
                ("channel_id", CHANNEL_ID_DEFAULT),
            )

        if CHANNEL_URL_DEFAULT:
            conn.execute(
                "INSERT OR IGNORE INTO settings VALUES (?, ?)",
                ("channel_url", CHANNEL_URL_DEFAULT),
            )


def get_setting(key, default=""):
    with db_connect() as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key=?",
            (key,),
        ).fetchone()

    return row["value"] if row else default


def set_setting(key, value):
    with db_connect() as conn:
        conn.execute("""
            INSERT INTO settings (key, value)
            VALUES (?, ?)
            ON CONFLICT(key)
            DO UPDATE SET value=excluded.value
        """, (key, value))


def save_user(user):
    if not user:
        return

    with db_connect() as conn:
        conn.execute("""
            INSERT INTO users
            (user_id, first_name, username, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
            first_name=excluded.first_name,
            username=excluded.username
        """, (
            user.id,
            user.first_name or "",
            user.username or "",
            datetime.now(timezone.utc).isoformat(),
        ))


def is_admin(user_id):
    with db_connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM admins WHERE user_id=?",
            (user_id,),
        ).fetchone()

    return row is not None


def add_admin(user_id, added_by):
    with db_connect() as conn:
        conn.execute("""
            INSERT OR IGNORE INTO admins
            (user_id, added_by, created_at)
            VALUES (?, ?, ?)
        """, (
            user_id,
            added_by,
            datetime.now(timezone.utc).isoformat(),
        ))


def remove_admin(user_id):
    if user_id == OWNER_ID:
        return False

    with db_connect() as conn:
        cur = conn.execute(
            "DELETE FROM admins WHERE user_id=?",
            (user_id,),
        )

    return cur.rowcount > 0


def get_movie(code):
    with db_connect() as conn:
        return conn.execute(
            "SELECT * FROM movies WHERE code=?",
            (code,),
        ).fetchone()


def save_movie(code, file_id, media_type, caption, uploaded_by):
    with db_connect() as conn:
        conn.execute("""
            INSERT INTO movies
            (code, file_id, media_type, caption, uploaded_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(code) DO UPDATE SET
            file_id=excluded.file_id,
            media_type=excluded.media_type,
            caption=excluded.caption,
            uploaded_by=excluded.uploaded_by,
            created_at=excluded.created_at
        """, (
            code,
            file_id,
            media_type,
            caption,
            uploaded_by,
            datetime.now(timezone.utc).isoformat(),
        ))


def delete_movie(code):
    with db_connect() as conn:
        cur = conn.execute(
            "DELETE FROM movies WHERE code=?",
            (code,),
        )

    return cur.rowcount > 0


# ================= TUGMALAR =================

USER_KEYBOARD = ReplyKeyboardMarkup(
    [[KeyboardButton("🗄 Boshqaruv")]],
    resize_keyboard=True,
)

ADMIN_KEYBOARD = ReplyKeyboardMarkup(
    [
        [
            KeyboardButton("📊 Statistika"),
            KeyboardButton("📩 Xabar yuborish"),
        ],
        [
            KeyboardButton("🎬 Kinolar"),
            KeyboardButton("🔐 Kanallar"),
        ],
        [
            KeyboardButton("👥 Adminlar"),
            KeyboardButton("⚙️ Sozlamalar"),
        ],
        [KeyboardButton("🏠 Asosiy menyu")],
    ],
    resize_keyboard=True,
)

MOVIES_KEYBOARD = ReplyKeyboardMarkup(
    [
        [
            KeyboardButton("📥 Kino yuklash"),
            KeyboardButton("✏️ Kino tahrirlash"),
        ],
        [
            KeyboardButton("🗑 Kino o‘chirish"),
            KeyboardButton("📃 Kino ro‘yxati"),
        ],
        [KeyboardButton("⬅️ Orqaga")],
    ],
    resize_keyboard=True,
)

CHANNELS_KEYBOARD = ReplyKeyboardMarkup(
    [
        [KeyboardButton("🔗 Kanal ma’lumotlari")],
        [
            KeyboardButton("🆔 Kanal ID o‘zgartirish"),
            KeyboardButton("🌐 Kanal havolasini o‘zgartirish"),
        ],
        [KeyboardButton("⬅️ Orqaga")],
    ],
    resize_keyboard=True,
)

ADMINS_KEYBOARD = ReplyKeyboardMarkup(
    [
        [KeyboardButton("📋 Adminlar ro‘yxati")],
        [
            KeyboardButton("➕ Admin qo‘shish"),
            KeyboardButton("➖ Admin o‘chirish"),
        ],
        [KeyboardButton("⬅️ Orqaga")],
    ],
    resize_keyboard=True,
)

SETTINGS_KEYBOARD = ReplyKeyboardMarkup(
    [
        [KeyboardButton("ℹ️ Bot haqida")],
        [KeyboardButton("⬅️ Orqaga")],
    ],
    resize_keyboard=True,
)


def join_keyboard(url):
    buttons = []

    if url:
        buttons.append([
            InlineKeyboardButton(
                "📢 Kanalga obuna bo‘lish",
                url=url,
            )
        ])

    buttons.append([
        InlineKeyboardButton(
            "✅ Obunani tekshirish",
            callback_data="check_subscription",
        )
    ])

    return InlineKeyboardMarkup(buttons)


# ================= YORDAMCHI FUNKSIYALAR =================

async def subscribed(user_id):
    channel_id = get_setting(
        "channel_id",
        CHANNEL_ID_DEFAULT,
    )

    if not channel_id:
        return False

    try:
        member = await application.bot.get_chat_member(
            chat_id=channel_id,
            user_id=user_id,
        )

        return member.status in (
            "creator",
            "administrator",
            "member",
        ) or (
            member.status == "restricted"
            and getattr(member, "is_member", False)
        )

    except TelegramError as error:
        logger.warning("Obuna tekshirish xatosi: %s", error)
        return False


async def ask_to_join(message):
    url = get_setting(
        "channel_url",
        CHANNEL_URL_DEFAULT,
    )

    channel_id = get_setting(
        "channel_id",
        CHANNEL_ID_DEFAULT,
    )

    if not channel_id:
        await message.reply_text(
            "⚠️ Obuna kanali hali sozlanmagan."
        )
        return

    await message.reply_text(
        "🔒 Kinolarni ko‘rish uchun avval kanalimizga obuna bo‘ling.\n\n"
        "Obuna bo‘lgach, tekshirish tugmasini bosing.",
        reply_markup=join_keyboard(url),
    )


async def send_movie(chat_id, movie, context):
    caption = movie["caption"] or "🎬 CineBox orqali tomosha qiling!"

    if movie["media_type"] == "video":
        await context.bot.send_video(
            chat_id=chat_id,
            video=movie["file_id"],
            caption=caption,
        )
    else:
        await context.bot.send_document(
            chat_id=chat_id,
            document=movie["file_id"],
            caption=caption,
        )


def clear_state(context):
    context.user_data.pop("state", None)
    context.user_data.pop("movie_code", None)


async def show_admin_panel(message):
    await message.reply_text(
        "🛠 Admin paneliga xush kelibsiz!\n\n"
        "Quyidagi amallardan birini tanlang:",
        reply_markup=ADMIN_KEYBOARD,
    )


async def show_movie_list(message):
    with db_connect() as conn:
        rows = conn.execute(
            "SELECT code FROM movies ORDER BY created_at DESC LIMIT 100"
        ).fetchall()

    if not rows:
        await message.reply_text("📭 Hozircha kinolar yo‘q.")
        return

    text = "📃 Kinolar ro‘yxati:\n\n"

    for row in rows:
        text += f"🎬 {row['code']}\n"

    await message.reply_text(text)


# ================= START =================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_state(context)

    user = update.effective_user
    save_user(user)

    name = user.first_name or "do‘st"

    if is_admin(user.id):
        await update.message.reply_text(
            f"👋 Assalomu alaykum, {name}!\n"
            "CineBoxBot'imizga xush kelibsiz.\n\n"
            "✍🏻 Kino kodini yuboring...",
            reply_markup=USER_KEYBOARD,
        )
        return

    if not await subscribed(user.id):
        await ask_to_join(update.message)
        return

    await update.message.reply_text(
        f"👋 Assalomu alaykum, {name}!\n"
        "CineBoxBot'imizga xush kelibsiz.\n\n"
        "✍🏻 Kino kodini yuboring..."
    )


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    clear_state(context)

    if is_admin(update.effective_user.id):
        await update.message.reply_text(
            "❎ Amal bekor qilindi.",
            reply_markup=ADMIN_KEYBOARD,
        )
    else:
        await update.message.reply_text("❎ Amal bekor qilindi.")


# ================= OBUNANI TEKSHIRISH =================

async def check_subscription_callback(update, context):
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    save_user(query.from_user)

    if is_admin(user_id) or await subscribed(user_id):
        await query.edit_message_text(
            "✅ Obuna tasdiqlandi!\n\n"
            "✍🏻 Endi kino kodini yuboring."
        )
    else:
        await query.answer(
            "Hali kanalga obuna bo‘lmagansiz.",
            show_alert=True,
        )


# ================= KINO YUKLASH =================

async def handle_media(update, context):
    user_id = update.effective_user.id
    save_user(update.effective_user)

    state = context.user_data.get("state")

    if not is_admin(user_id):
        if not await subscribed(user_id):
            await ask_to_join(update.message)
        else:
            await update.message.reply_text(
                "✍🏻 Kino kodini yuboring."
            )
        return

    if state not in ("upload_media", "edit_media"):
        await update.message.reply_text(
            "Avval 📥 Kino yuklash tugmasini bosing."
        )
        return

    message = update.message

    if message.video:
        file_id = message.video.file_id
        media_type = "video"
        caption = message.caption or ""

    elif message.document:
        file_id = message.document.file_id
        media_type = "document"
        caption = message.caption or ""

    else:
        await message.reply_text(
            "❗ Videoni yoki video faylni yuboring."
        )
        return

    code = context.user_data.get("movie_code")

    if not code:
        clear_state(context)
        await message.reply_text(
            "❌ Kod topilmadi. Qaytadan boshlang."
        )
        return

    save_movie(
        code,
        file_id,
        media_type,
        caption,
        user_id,
    )

    clear_state(context)

    await message.reply_text(
        f"✅ {code} kodi bilan kino saqlandi!",
        reply_markup=MOVIES_KEYBOARD,
    )


# ================= MATN VA MENYULAR =================

async def handle_text(update, context):
    message = update.message
    user = update.effective_user
    user_id = user.id
    text = (message.text or "").strip()

    save_user(user)

    if not text:
        return

    state = context.user_data.get("state")
    admin = is_admin(user_id)

    # -------- KINO KODI --------

    if state == "upload_code" and admin:
        code = text

        if len(code) > 40 or any(ch.isspace() for ch in code):
            await message.reply_text(
                "❗ Kod 1–40 belgidan iborat bo‘lsin. "
                "Bo‘sh joy ishlatmang."
            )
            return

        context.user_data["movie_code"] = code
        context.user_data["state"] = "upload_media"

        note = ""
        if get_movie(code):
            note = "\n⚠️ Bu kod mavjud. Yangi video eskisini almashtiradi."

        await message.reply_text(
            f"✅ {code} kodi qabul qilindi.{note}\n\n"
            "🎥 Endi kinoni video yoki fayl sifatida yuboring."
        )
        return

    # -------- KINO TAHRIRLASH --------

    if state == "edit_code" and admin:
        movie = get_movie(text)

        if not movie:
            await message.reply_text(
                "❌ Bu kod topilmadi. Boshqa kod kiriting."
            )
            return

        context.user_data["movie_code"] = text
        context.user_data["state"] = "edit_media"

        await message.reply_text(
            f"✏️ {text} kodi topildi.\n"
            "Yangi videoni yuboring."
        )
        return

    # -------- KINO O‘CHIRISH --------

    if state == "delete_code" and admin:
        clear_state(context)

        if delete_movie(text):
            await message.reply_text(
                f"✅ {text} kodi bilan kino o‘chirildi.",
                reply_markup=MOVIES_KEYBOARD,
            )
        else:
            await message.reply_text(
                "❌ Bunday kod topilmadi.",
                reply_markup=MOVIES_KEYBOARD,
            )
        return

    # -------- XABAR YUBORISH --------

    if state == "broadcast" and admin:
        clear_state(context)

        with db_connect() as conn:
            rows = conn.execute(
                "SELECT user_id FROM users"
            ).fetchall()

        sent = 0
        failed = 0

        status = await message.reply_text(
            "📤 Xabar yuborilmoqda..."
        )

        for row in rows:
            try:
                await context.bot.send_message(
                    chat_id=row["user_id"],
                    text=text,
                )
                sent += 1
            except TelegramError:
                failed += 1

        await status.edit_text(
            f"✅ Xabar yuborish tugadi.\n\n"
            f"📨 Yuborildi: {sent}\n"
            f"❌ Yetkazilmadi: {failed}"
        )

        await message.reply_text(
            "Admin panel:",
            reply_markup=ADMIN_KEYBOARD,
        )
        return

    # -------- ADMIN QO‘SHISH --------

    if state == "add_admin" and admin:
        clear_state(context)

        if not text.isdigit():
            await message.reply_text(
                "❗ Telegram ID faqat raqamlardan iborat bo‘lsin.",
                reply_markup=ADMINS_KEYBOARD,
            )
            return

        if user_id != OWNER_ID:
            await message.reply_text(
                "⛔ Faqat asosiy admin admin qo‘sha oladi.",
                reply_markup=ADMINS_KEYBOARD,
            )
            return

        new_id = int(text)
        add_admin(new_id, user_id)

        await message.reply_text(
            f"✅ {new_id} admin qilib qo‘shildi.",
            reply_markup=ADMINS_KEYBOARD,
        )
        return

    # -------- ADMIN O‘CHIRISH --------

    if state == "remove_admin" and admin:
        clear_state(context)

        if user_id != OWNER_ID:
            await message.reply_text(
                "⛔ Faqat asosiy admin adminni o‘chira oladi.",
                reply_markup=ADMINS_KEYBOARD,
            )
            return

        if not text.isdigit():
            await message.reply_text(
                "❗ Telegram ID noto‘g‘ri.",
                reply_markup=ADMINS_KEYBOARD,
            )
            return

        target = int(text)

        if remove_admin(target):
            await message.reply_text(
                "✅ Admin o‘chirildi.",
                reply_markup=ADMINS_KEYBOARD,
            )
        else:
            await message.reply_text(
                "❌ Admin topilmadi yoki asosiy adminni o‘chirib bo‘lmaydi.",
                reply_markup=ADMINS_KEYBOARD,
            )
        return

    # -------- KANAL ID --------

    if state == "set_channel_id" and admin:
        if not (text.startswith("-100") and text[1:].isdigit()):
            await message.reply_text(
                "❗ Kanal ID -100 bilan boshlanishi kerak."
            )
            return

        set_setting("channel_id", text)
        clear_state(context)

        await message.reply_text(
            "✅ Kanal ID saqlandi.",
            reply_markup=CHANNELS_KEYBOARD,
        )
        return

    # -------- KANAL HAVOLASI --------

    if state == "set_channel_url" and admin:
        if not text.startswith("https://t.me/"):
            await message.reply_text(
                "❗ To‘g‘ri Telegram havolasini yuboring."
            )
            return

        set_setting("channel_url", text)
        clear_state(context)

        await message.reply_text(
            "✅ Kanal havolasi saqlandi.",
            reply_markup=CHANNELS_KEYBOARD,
        )
        return

    # ================= ADMIN MENYUSI =================

    if text == "🗄 Boshqaruv" and admin:
        clear_state(context)
        await show_admin_panel(message)
        return

    if text == "🏠 Asosiy menyu" and admin:
        clear_state(context)

        await message.reply_text(
            "👋 CineBoxBot bosh sahifasi.\n\n"
            "✍🏻 Kino kodini yuboring.",
            reply_markup=USER_KEYBOARD,
        )
        return

    # -------- KINOLAR --------

    if text == "🎬 Kinolar" and admin:
        clear_state(context)

        await message.reply_text(
            "🎬 Kinolar bo‘limidasiz.\n"
            "Quyidagi amallardan birini tanlang:",
            reply_markup=MOVIES_KEYBOARD,
        )
        return

    if text == "📥 Kino yuklash" and admin:
        clear_state(context)
        context.user_data["state"] = "upload_code"

        await message.reply_text(
            "🔢 Kino qaysi kodga yuklansin?\n\n"
            "Kodni kiriting:"
        )
        return

    if text == "✏️ Kino tahrirlash" and admin:
        clear_state(context)
        context.user_data["state"] = "edit_code"

        await message.reply_text(
            "✏️ Tahrirlanadigan kino kodini kiriting:"
        )
        return

    if text == "🗑 Kino o‘chirish" and admin:
        clear_state(context)
        context.user_data["state"] = "delete_code"

        await message.reply_text(
            "🗑 O‘chiriladigan kino kodini kiriting:"
        )
        return

    if text == "📃 Kino ro‘yxati" and admin:
        await show_movie_list(message)
        return

    # -------- KANALLAR --------

    if text == "🔐 Kanallar" and admin:
        clear_state(context)

        await message.reply_text(
            "🔐 Kanallar bo‘limi:",
            reply_markup=CHANNELS_KEYBOARD,
        )
        return

    if text == "🔗 Kanal ma’lumotlari" and admin:
        channel_id = get_setting(
            "channel_id",
            CHANNEL_ID_DEFAULT,
        ) or "Kiritilmagan"

        channel_url = get_setting(
            "channel_url",
            CHANNEL_URL_DEFAULT,
        ) or "Kiritilmagan"

        await message.reply_text(
            f"🆔 Kanal ID: {channel_id}\n"
            f"🌐 Kanal havolasi: {channel_url}\n\n"
            "Bot kanalga admin qilib qo‘shilgan bo‘lishi kerak.",
            reply_markup=CHANNELS_KEYBOARD,
        )
        return

    if text == "🆔 Kanal ID o‘zgartirish" and admin:
        clear_state(context)
        context.user_data["state"] = "set_channel_id"

        await message.reply_text(
            "Kanalning raqamli ID sini yuboring:\n"
            "Masalan: -1001234567890"
        )
        return

    if text == "🌐 Kanal havolasini o‘zgartirish" and admin:
        clear_state(context)
        context.user_data["state"] = "set_channel_url"

        await message.reply_text(
            "Kanal havolasini yuboring:\n"
            "Masalan: https://t.me/kanal_nomi"
        )
        return

    # -------- ADMINLAR --------

    if text == "👥 Adminlar" and admin:
        clear_state(context)

        await message.reply_text(
            "👥 Adminlar bo‘limi:",
            reply_markup=ADMINS_KEYBOARD,
        )
        return

    if text == "📋 Adminlar ro‘yxati" and admin:
        with db_connect() as conn:
            rows = conn.execute(
                "SELECT user_id FROM admins ORDER BY user_id"
            ).fetchall()

        body = "\n".join(
            f"• {row['user_id']}" for row in rows
        )

        await message.reply_text(
            "👥 Adminlar ro‘yxati:\n\n" + (body or "Admin yo‘q."),
            reply_markup=ADMINS_KEYBOARD,
        )
        return

    if text == "➕ Admin qo‘shish" and admin:
        if user_id != OWNER_ID:
            await message.reply_text(
                "⛔ Faqat asosiy admin admin qo‘sha oladi."
            )
            return

        clear_state(context)
        context.user_data["state"] = "add_admin"

        await message.reply_text(
            "➕ Yangi adminning Telegram ID raqamini yuboring:"
        )
        return

    if text == "➖ Admin o‘chirish" and admin:
        if user_id != OWNER_ID:
            await message.reply_text(
                "⛔ Faqat asosiy admin adminni o‘chira oladi."
            )
            return

        clear_state(context)
        context.user_data["state"] = "remove_admin"

        await message.reply_text(
            "➖ O‘chiriladigan adminning Telegram ID raqamini yuboring:"
        )
        return

    # -------- STATISTIKA --------

    if text == "📊 Statistika" and admin:
        with db_connect() as conn:
            users_count = conn.execute(
                "SELECT COUNT(*) AS n FROM users"
            ).fetchone()["n"]

            movies_count = conn.execute(
                "SELECT COUNT(*) AS n FROM movies"
            ).fetchone()["n"]

            admins_count = conn.execute(
                "SELECT COUNT(*) AS n FROM admins"
            ).fetchone()["n"]

        await message.reply_text(
            "📊 CineBoxBot statistikasi\n\n"
            f"👤 Foydalanuvchilar: {users_count}\n"
            f"🎬 Kinolar: {movies_count}\n"
            f"🛠 Adminlar: {admins_count}",
            reply_markup=ADMIN_KEYBOARD,
        )
        return

    # -------- XABAR YUBORISH --------

    if text == "📩 Xabar yuborish" and admin:
        clear_state(context)
        context.user_data["state"] = "broadcast"

        await message.reply_text(
            "📩 Barcha foydalanuvchilarga yuboriladigan "
            "xabar matnini kiriting.\n\n"
            "Bekor qilish: /cancel"
        )
        return

    # -------- SOZLAMALAR --------

    if text == "⚙️ Sozlamalar" and admin:
        clear_state(context)

        await message.reply_text(
            "⚙️ Sozlamalar bo‘limi:",
            reply_markup=SETTINGS_KEYBOARD,
        )
        return

    if text == "ℹ️ Bot haqida" and admin:
        await message.reply_text(
            "🎬 CineBoxBot — kino kodlari orqali "
            "kinolarni topish va boshqarish boti.",
            reply_markup=SETTINGS_KEYBOARD,
        )
        return

    if text == "⬅️ Orqaga" and admin:
        clear_state(context)
        await show_admin_panel(message)
        return

    # ================= KINO QIDIRISH =================

    if not admin and not await subscribed(user_id):
        await ask_to_join(message)
        return

    movie = get_movie(text)

    if not movie:
        await message.reply_text(
            "❌ Bu kod bo‘yicha kino topilmadi.\n"
            "Kodni tekshirib, qayta yuboring."
        )
        return

    try:
        await send_movie(
            message.chat_id,
            movie,
            context,
        )
    except TelegramError as error:
        logger.exception("Kino yuborishda xato: %s", error)

        await message.reply_text(
            "❌ Kinoni yuborib bo‘lmadi. Admin bilan bog‘laning."
        )


# ================= BUYRUQLAR =================

async def list_command(update, context):
    if not is_admin(update.effective_user.id):
        return

    await show_movie_list(update.message)


async def delete_command(update, context):
    if not is_admin(update.effective_user.id):
        return

    if not context.args:
        await update.message.reply_text(
            "Foydalanish: /delete KOD"
        )
        return

    code = context.args[0]

    if delete_movie(code):
        await update.message.reply_text(
            f"✅ {code} kodi o‘chirildi."
        )
    else:
        await update.message.reply_text(
            "❌ Bunday kod topilmadi."
        )


async def error_handler(update, context):
    logger.exception(
        "Botda xatolik yuz berdi:",
        exc_info=context.error,
    )


# ================= RENDER WEBHOOK =================

def main():
    global application

    db_init()

    if not BASE_URL:
        raise RuntimeError(
            "RENDER_EXTERNAL_URL topilmadi!"
        )

    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .build()
    )

    application = app

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CommandHandler("list", list_command))
    app.add_handler(CommandHandler("delete", delete_command))

    app.add_handler(
        CallbackQueryHandler(
            check_subscription_callback,
            pattern="^check_subscription$",
        )
    )

    app.add_handler(
        MessageHandler(
            filters.VIDEO | filters.Document.ALL,
            handle_media,
        )
    )

    app.add_handler(
        MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            handle_text,
        )
    )

    app.add_error_handler(error_handler)

    app.run_webhook(
        listen="0.0.0.0",
        port=PORT,
        url_path=WEBHOOK_PATH,
        webhook_url=f"{BASE_URL}/{WEBHOOK_PATH}",
        drop_pending_updates=True,
    )


if __name__ == "__main__":
    main()
