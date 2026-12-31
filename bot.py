import os
import logging
from dotenv import load_dotenv
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, CallbackQueryHandler
from telegram import InlineKeyboardButton, InlineKeyboardMarkup

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN")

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
    await update.message.reply_text("STANDA - /start pou kòmanse.")
async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == "start":
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("📋 STANDA BOT", callback_data="STANDA BOT"),
                InlineKeyboardButton("🛟 SIPÒ", callback_data="support")
            ]
        ])

        await query.message.reply_text(
            "Chwazi sa ou vle fè:",
            reply_markup=keyboard
        )

    elif query.data == "menu":
        await query.message.reply_text("📋 STANDA BOT STANDA ap prepare.")

    elif query.data == "support":
        await query.message.reply_text("🛟 SIPÒ STANDA ap prepare.")

def main():
    if not TOKEN:
        print("BOT_TOKEN pa jwenn!")
        return

    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(CommandHandler("help", help_command))

    print("STANDA IS RUNNING!")
    app.run_polling()


if __name__ == "__main__":
    main()
