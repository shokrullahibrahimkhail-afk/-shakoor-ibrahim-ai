
import os
import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request, HTTPException
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

BOT_TOKEN = os.environ["BOT_TOKEN"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
OWNER_ID = int(os.environ["OWNER_ID"])
MODEL = os.getenv("MODEL", "gemini-2.5-flash")
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]
BASE_URL = os.environ["RENDER_EXTERNAL_URL"].rstrip("/")

bot_app = (
    Application.builder()
    .token(BOT_TOKEN)
    .updater(None)
    .build()
)

history = {}

async def ask_ai(user_id, question):
    messages = history.get(user_id, [])
    messages.append({"role": "user", "parts": [{"text": question}]})
    messages = messages[-12:]

    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{MODEL}:generateContent?key={GEMINI_API_KEY}"
    )

    payload = {
        "systemInstruction": {
            "parts": [{"text":
                "You are Shakoor Ibrahim AI, a helpful personal assistant. "
                "Reply in the user's language, especially Dari Persian. "
                "Be accurate, clear, respectful and concise."
            }]
        },
        "contents": messages,
    }

    async with httpx.AsyncClient(timeout=90) as client:
        response = await client.post(url, json=payload)
        response.raise_for_status()
        data = response.json()

    answer = data["candidates"][0]["content"]["parts"][0]["text"]
    history[user_id] = messages + [
        {"role": "model", "parts": [{"text": answer}]}
    ]
    return answer

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return
    await update.message.reply_text(
        "سلام! من شکور ابراهیم AI هستم.\n"
        "دستیار شخصی شما آماده خدمت است.\n"
        "هر پرسشی دارید بنویسید."
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return
    await update.message.reply_text(
        "پیام خود را بنویسید تا پاسخ بدهم.\n"
        "/clear پاک کردن حافظه گفتگو\n"
        "/help راهنما"
    )

async def clear(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return
    history.pop(OWNER_ID, None)
    await update.message.reply_text("حافظه این گفتگو پاک شد.")

async def chat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        return

    question = update.message.text
    await update.message.reply_text("در حال بررسی...")

    try:
        answer = await ask_ai(OWNER_ID, question)
        for start_index in range(0, len(answer), 4000):
            await update.message.reply_text(answer[start_index:start_index + 4000])
    except Exception:
        log.exception("AI request failed")
        await update.message.reply_text(
            "در پاسخ‌گویی مشکل پیش آمد. لطفاً دوباره تلاش کنید."
        )

bot_app.add_handler(CommandHandler("start", start))
bot_app.add_handler(CommandHandler("help", help_command))
bot_app.add_handler(CommandHandler("clear", clear))
bot_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, chat))

@asynccontextmanager
async def lifespan(app: FastAPI):
    await bot_app.initialize()
    await bot_app.start()
    await bot_app.bot.set_webhook(
        url=f"{BASE_URL}/telegram/{WEBHOOK_SECRET}",
        secret_token=WEBHOOK_SECRET,
    )
    yield
    await bot_app.bot.delete_webhook()
    await bot_app.stop()
    await bot_app.shutdown()

app = FastAPI(lifespan=lifespan)

@app.get("/")
async def home():
    return {"status": "Shakoor Ibrahim AI is running"}

@app.post("/telegram/{secret}")
async def telegram_webhook(secret: str, request: Request):
    if secret != WEBHOOK_SECRET:
        raise HTTPException(status_code=403)

    supplied = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token", ""
    )
    if supplied != WEBHOOK_SECRET:
        raise HTTPException(status_code=403)

    data = await request.json()
    update = Update.de_json(data, bot_app.bot)
    await bot_app.update_queue.put(update)
    return {"ok": True}
