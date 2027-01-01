import os
import logging
from pathlib import Path
import json
import requests
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, CallbackQueryHandler
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import MessageHandler, filters
load_dotenv()
TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
API_SECRET = os.getenv("API_SECRET")
API_URL = os.getenv("STANDA_API_URL", "").rstrip("/")

logging.basicConfig(level=logging.INFO)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = """Bonjou mwen STANDA
Mwen se yon bot ki entèlijn anpil
Mwen la pou ede w ak trading ,
1.Map analize mache pou ou
2. Map bay siyal mache ou vle a
3. Mwen ka skane mache pou ou epi bay siyal la
4. Map ka trade otomatik pou ou sou nenpòt mache a
5. Map ede w jere kòb ou
 N.b: Toujou soje trading gen anpil risk ladan l, si w fèm konfyans map edew jere yo
Mèsi"""
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("🚀 START", callback_data="start")]
    ])

    with open("robot.png", "rb") as photo:
        await update.message.reply_photo(
            photo=photo,
            caption=message,
            reply_markup=keyboard
        )
async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text("STANDA - /start pou kòmanse.")


async def receive_payment_proof(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    message = update.effective_message

    if not ADMIN_ID:
        await message.reply_text("Administratè a poko konfigire.")
        return

    caption = f"📤 NOUVO PRÈV PEMAN\n👤 {user.full_name}\n🆔 {user.id}"
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("🟡 APWOUVE BAZIK", callback_data=f"approve:bazik:{user.id}")],
        [InlineKeyboardButton("🟢 APWOUVE MWAYEN", callback_data=f"approve:mwayen:{user.id}")],
        [InlineKeyboardButton("🔵 APWOUVE STANDA", callback_data=f"approve:standa:{user.id}")],
        [InlineKeyboardButton("❌ REFIZE", callback_data=f"reject:{user.id}")]
    ])

    if message.photo:
        await context.bot.send_photo(
            chat_id=ADMIN_ID,
            photo=message.photo[-1].file_id,
            caption=caption,
            reply_markup=keyboard
        )
    elif message.document and message.document.mime_type == "application/pdf":
        await context.bot.send_document(
            chat_id=ADMIN_ID,
            document=message.document.file_id,
            caption=caption,
            reply_markup=keyboard
        )
    else:
        await message.reply_text("Voye prèv peman an kòm foto oswa PDF.")
        return

    await message.reply_text("✅ Prèv peman ou resevwa. Li pral verifye.")



def record_successful_scan(user_id):
    """Anrejistre yon scan sèlman apre analiz la reyisi."""
    file = Path(__file__).with_name("subscriptions.json")
    data = json.loads(file.read_text()) if file.exists() else {}
    uid = str(user_id)
    sub = data.get(uid)

    if not sub or sub.get("active") is not True:
        return False

    today = datetime.now(timezone.utc).date().isoformat()

    if sub.get("scan_date") != today:
        sub["scan_date"] = today
        sub["scans_used"] = 0

    limit = sub.get("scans_per_day", 0)
    used = sub.get("scans_used", 0)

    if limit is not None and used >= limit:
        return False

    sub["scans_used"] = used + 1
    file.write_text(json.dumps(data, indent=4, ensure_ascii=False))
    return True


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data.startswith(("webapprove:", "webreject:")):
        if query.from_user.id != ADMIN_ID:
            await query.answer("Ou pa otorize.", show_alert=True)
            return

        parts = query.data.split(":")
        action = "approve" if parts[0] == "webapprove" else "reject"
        customer_id = parts[-1]
        plan = parts[1] if action == "approve" else None

        if not API_URL or not API_SECRET:
            await query.message.reply_text("API Render la poko konfigire.")
            return

        payload = {
            "customer_id": customer_id,
            "action": action,
            "plan": plan
        }

        try:
            response = requests.post(
                f"{API_URL}/api/admin-decision",
                json=payload,
                headers={"X-API-SECRET": API_SECRET},
                timeout=20
            )
            result = response.json()

            if not response.ok or not result.get("success"):
                await query.message.reply_text(
                    "API REFIZE DESIZYON AN: " +
                    result.get("error", "Erè enkoni.")
                )
                return

        except Exception:
            await query.message.reply_text(
                "KONEKSYON AK RENDER ECHWE. Eseye ankò."
            )
            return

        status = "PEMAN APWOUVE" if action == "approve" else "PEMAN REFIZE"

        await query.message.edit_caption(
            caption=f"{query.message.caption or ''}\\n\\n✅ {status}\\n🆔 {customer_id}",
            reply_markup=None
        )
        return

    if query.data.startswith(("approve:", "reject:")):
        if query.from_user.id != ADMIN_ID:
            await query.answer("Ou pa otorize.", show_alert=True)
            return

        parts = query.data.split(":")
        action = parts[0]

        if action == "approve":
            plan = parts[1]
            user_id = int(parts[2])
            plans = {
                "bazik": {"name": "PLAN BAZIK", "price": 10, "points": 250, "scans": 3},
                "mwayen": {"name": "PLAN MWAYEN", "price": 25, "points": 1000, "scans": 10},
                "standa": {"name": "PLAN STANDA", "price": 50, "points": None, "scans": 50}
            }

            if plan not in plans:
                await query.answer("Plan sa a pa egziste.", show_alert=True)
                return

            info = plans[plan]
            now = datetime.now(timezone.utc)
            expiry = now + timedelta(days=30)
            file = Path(__file__).with_name("subscriptions.json")

            try:
                data = json.loads(file.read_text()) if file.exists() else {}
            except (json.JSONDecodeError, OSError):
                await query.answer("Erè nan fichye abònman an.", show_alert=True)
                return

            data[str(user_id)] = {
                "plan": info["name"],
                "price_usd": info["price"],
                "points": info["points"],
                "scans_per_day": info["scans"],
                "start_date": now.isoformat(),
                "expiry_date": expiry.isoformat(),
                "active": True
            }

            file.write_text(json.dumps(data, indent=2, ensure_ascii=False))
            point_text = "San limit" if info["points"] is None else str(info["points"])

            await context.bot.send_message(
                chat_id=user_id,
                text=(
                    f"🎉 Peman ou apwouve!\n"
                    f"Plan: {info['name']}\n"
                    f"Pwen: {point_text}\n"
                    f"Scan pa jou: {info['scans']}\n"
                    f"Dire: 30 jou\n"
                    f"Ekspirasyon: {expiry.strftime('%d/%m/%Y')}"
                )
            )
            status = f"✅ {info['name']} AKTIVE"

        else:
            user_id = int(parts[1])
            await context.bot.send_message(
                chat_id=user_id,
                text="❌ Prèv peman ou refize. Tanpri kontakte sipò STANDA."
            )
            status = "❌ PEMAN REFIZE"

        await query.message.edit_caption(
            caption=f"{query.message.caption or ''}\n\n{status}",
            reply_markup=None
        )
        await query.answer("Aksyon an fèt.")
        return

    if query.data == "scan_status":
        user_id = str(query.from_user.id)
        file = Path(__file__).with_name("subscriptions.json")

        try:
            data = json.loads(file.read_text()) if file.exists() else {}
        except (json.JSONDecodeError, OSError):
            await query.message.reply_text("Erè nan done abònman yo.")
            return

        sub = data.get(user_id)

        if not sub or sub.get("active") is not True:
            await query.message.reply_text(
                "❌ Ou pa gen abònman aktif. Tanpri chwazi yon plan STANDA."
            )
            return

        points = "San limit" if sub.get("points") is None else str(sub.get("points", 0))

        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔍 MANDE YON SCAN", callback_data="request_scan")]
        ])

        await query.message.reply_text(
            f"📊 ESTATI ABÒNMAN OU\n\n"
            f"📦 Plan: {sub.get('plan', 'Pa konnen')}\n"
            f"⭐ Pwen: {points}\n"
            f"🔍 Scan pa jou: {sub.get('scans_per_day', 0)}\n"
            f"⏰ Ekspirasyon: {sub.get('expiry_date', 'Pa konnen')}\n"
            "✅ Estati: AKTIF",
            reply_markup=keyboard
        )
        return

    if query.data == "request_scan":
        user_id = str(query.from_user.id)
        file = Path(__file__).with_name("subscriptions.json")

        try:
            data = json.loads(file.read_text()) if file.exists() else {}
        except (json.JSONDecodeError, OSError):
            await query.message.reply_text("Erè nan done abònman yo.")
            return

        sub = data.get(user_id)

        if not sub or sub.get("active") is not True:
            await query.message.reply_text("Ou pa gen abònman aktif.")
            return

        today = datetime.now(timezone.utc).date().isoformat()
        used = sub.get("scans_used", 0) if sub.get("scan_date") == today else 0
        limit = sub.get("scans_per_day", 0)
        remaining = max(0, limit - used)

        if remaining <= 0:
            await query.message.reply_text("Limit scan ou pou jodi a fini.")
            return

        await query.message.reply_text(
            f"🔍 Demann ou resevwa.\n"
            f"Scan ki rete jodi a: {remaining}\n"
            "Motè analiz la poko konekte; okenn scan pa konsome."
        )
        return

    if query.data == "search_customer":
        if query.from_user.id != ADMIN_ID:
            await query.message.reply_text("Ou pa otorize.")
            return

        context.user_data["waiting_customer_search"] = True
        await query.message.reply_text(
            "🔎 Voye ID Telegram kliyan ou vle chèche a:"
        )
        return

    if query.data == "check_expiration":
        if query.from_user.id != ADMIN_ID:
            await query.message.reply_text("Ou pa otorize.")
            return

        await check_expired_subscriptions(context)
        await query.message.reply_text(
            "✅ Verifikasyon ekspirasyon an fini!"
        )
        return

    if query.data == "admin_dashboard":
        await admin_dashboard(update, context)
        await query.answer()
        return

    if query.data == "start":
        buttons = [
            InlineKeyboardButton("📋 STANDA BOT", callback_data="menu"),
            InlineKeyboardButton("🛟 SIPÒ", callback_data="support")
        ]

        if update.effective_user.id == ADMIN_ID:
            buttons.append(
                InlineKeyboardButton("📊 DASHBOARD ADMIN", callback_data="admin_dashboard")
            )

        keyboard = InlineKeyboardMarkup([buttons])

        await query.message.reply_text(
            "Chwazi sa ou vle fè:",
            reply_markup=keyboard
        )

    elif query.data == "menu":
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("📊 ESTATI ABÒNMAN MWEN", callback_data="scan_status")]
        ])
        await query.message.reply_text(
            "📋 BYENVINI NAN STANDA BOT\nChwazi sèvis ou vle itilize:",
            reply_markup=keyboard
        )

    elif query.data == "support":
        await query.message.reply_text("🛟 SIPÒ STANDA ap prepare.")



async def receive_customer_search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return

    if not context.user_data.get("waiting_customer_search"):
        return

    context.user_data["waiting_customer_search"] = False
    customer_id = update.message.text.strip()

    if not customer_id.isdigit():
        await update.message.reply_text("❌ ID a dwe gen chif sèlman.")
        return

    file = Path(__file__).with_name("subscriptions.json")

    try:
        data = json.loads(file.read_text()) if file.exists() else {}
    except (json.JSONDecodeError, OSError):
        await update.message.reply_text("Erè nan fichye abònman an.")
        return

    sub = data.get(customer_id)

    if not sub:
        await update.message.reply_text("❌ Mwen pa jwenn abònman kliyan sa a.")
        return

    points = "San limit" if sub.get("points") is None else str(sub.get("points", 0))

    message = (
        "🔎 ENFÒMASYON KLIYAN\n\n"
        f"👤 ID: {customer_id}\n"
        f"📦 Plan: {sub.get('plan', 'Pa konnen')}\n"
        f"💵 Pri: ${sub.get('price_usd', 0)}\n"
        f"⭐ Pwen: {points}\n"
        f"📊 Scan pa jou: {sub.get('scans_per_day', 0)}\n"
        f"📅 Kòmansman: {sub.get('start_date', 'Pa konnen')}\n"
        f"⏰ Ekspirasyon: {sub.get('expiry_date', 'Pa konnen')}\n"
        f"📌 Estati: {'AKTIF' if sub.get('active') else 'PA AKTIF'}"
    )

    await update.message.reply_text(message)


async def check_expired_subscriptions(context: ContextTypes.DEFAULT_TYPE):
    file = Path(__file__).with_name("subscriptions.json")

    try:
        data = json.loads(file.read_text()) if file.exists() else {}
    except (json.JSONDecodeError, OSError):
        logging.exception("Pa kapab li subscriptions.json")
        return

    now = datetime.now(timezone.utc)
    expired_users = []

    for user_id, sub in data.items():
        if sub.get("active") is not True:
            continue

        try:
            expiry = datetime.fromisoformat(sub["expiry_date"])
            if expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=timezone.utc)
        except (KeyError, TypeError, ValueError):
            continue

        if expiry <= now:
            sub["active"] = False
            expired_users.append((user_id, sub.get("plan", "abònman")))

    if expired_users:
        try:
            file.write_text(json.dumps(data, indent=2, ensure_ascii=False))
        except OSError:
            logging.exception("Pa kapab sove subscriptions.json")
            return

        for user_id, plan_name in expired_users:
            try:
                await context.bot.send_message(
                    chat_id=int(user_id),
                    text=(
                        f"⏰ Abònman ou a ({plan_name}) ekspire.\n"
                        "Pou kontinye itilize STANDA, tanpri renouvle plan ou."
                    )
                )
            except Exception:
                logging.exception("Pa kapab avèti itilizatè %s", user_id)

async def admin_dashboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    if user.id != ADMIN_ID:
        await update.effective_message.reply_text("⛔ Ou pa otorize.")
        return

    file = Path(__file__).with_name("subscriptions.json")

    try:
        data = json.loads(file.read_text()) if file.exists() else {}
    except (json.JSONDecodeError, OSError):
        await update.effective_message.reply_text("Erè nan fichye abònman an.")
        return

    active = [
        (uid, sub) for uid, sub in data.items()
        if sub.get("active") is True
    ]

    bazik = sum(1 for _, sub in active if sub.get("plan") == "PLAN BAZIK")
    mwayen = sum(1 for _, sub in active if sub.get("plan") == "PLAN MWAYEN")
    standa = sum(1 for _, sub in active if sub.get("plan") == "PLAN STANDA")
    revenue = sum(float(sub.get("price_usd", 0)) for _, sub in active)

    from datetime import datetime, timezone
    now = datetime.now(timezone.utc)
    expired = []

    for uid, sub in data.items():
        try:
            expiry = datetime.fromisoformat(sub["expiry_date"])
            if expiry.tzinfo is None:
                expiry = expiry.replace(tzinfo=timezone.utc)
            if expiry <= now:
                expired.append((uid, sub))
        except (KeyError, TypeError, ValueError):
            continue

    message = (
        "📊 DASHBOARD ADMIN STANDA\n\n"
        f"👥 Kliyan ki poko ekspire: {len(active)}\n"
        f"⏰ Abònman ki ekspire: {len(expired)}\n"
        f"📊 Total abònman: {len(data)}\n"
        f"🟡 PLAN BAZIK: {bazik}\n"
        f"🟢 PLAN MWAYEN: {mwayen}\n"
        f"🔵 PLAN STANDA: {standa}\n"
        f"💰 Revni total: ${revenue:.2f}\n"
    )

    if active:
        message += "\n📋 LIS ABÒNEN YO\n"
        for uid, sub in active:
            message += (
                f"\n👤 ID: {uid}\n"
                f"Plan: {sub.get('plan', 'Pa konnen')}\n"
                f"Ekspirasyon: {sub.get('expiry_date', 'Pa konnen')}\n"
            )
    else:
        message += "\nPa gen abònen aktif pou kounye a."

    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("🔎 RECHÈCH KLIYAN", callback_data="search_customer")],
        [InlineKeyboardButton("⏰ VERIFYE EKSPIRASYON", callback_data="check_expiration")]
    ])

    await update.effective_message.reply_text(message, reply_markup=keyboard)



def main():
    if not TOKEN:
        print("BOT_TOKEN pa jwenn!")
        return

    app = Application.builder().token(TOKEN).build()

    if app.job_queue:
        app.job_queue.run_repeating(
            check_expired_subscriptions,
            interval=6 * 60 * 60,
            first=10
        )
    else:
        print("JOB QUEUE PA DISPONIB!")

    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.PHOTO | filters.Document.PDF, receive_payment_proof))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, receive_customer_search))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("admin", admin_dashboard))

    print("STANDA IS RUNNING!")
    app.run_polling()


if __name__ == "__main__":
    main()
