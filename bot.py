import os
import logging
import asyncio
from collections import defaultdict, deque

import httpx
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, ContextTypes, filters

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO
)
log = logging.getLogger("shakoor-ai")

BOT_TOKEN = os.environ["BOT_TOKEN"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
OWNER_ID = int(os.environ["OWNER_ID"])
MODEL = os.getenv("MODEL", "gemini-2.5-flash")

# Conversation history is kept in memory while this service is running.
history = defaultdict(lambda: deque(maxlen=16))
SYSTEM_PROMPT = (
    "You are Shakoor Ibrahim's private, professional AI assistant. "
    "Reply in the language used by the user, especially Dari Persian. "
    "Be accurate, practical, respectful, concise, and clear. "
    "Never claim to have performed actions outside this chat. "
    "Ask for confirmation before any consequential external action. "
    "Do not help with unauthorized access, account takeover, or bypassing security."
)

def is_owner(update: Update) -> bool:
    return bool(update.effective_user and update.effective_user.id == OWNER_ID)

async def deny(update: Update):
    if update.effective_message:
        await update.effective_message.reply_text("این ربات خصوصی است و فقط مالک اجازه استفاده دارد.")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update):
        return await deny(update)
    await update.message.reply_text(
        "سلام! من دستیار هوشمند شخصی «شکور ابراهیم» هستم.\n\n"
        "پیام خود را بفرستید تا کمک کنم.\n"
        "/help — راهنما\n"
        "/clear — پاک‌کردن سابقه گفتگوی جاری"
    )

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update):
        return await deny(update)
    await update.message.reply_text(
        "راهنمای شکور ابراهیم AI\n\n"
        "• پرسش و پاسخ هوشمند\n"
        "• نوشتن و ویرایش متن و نامه\n"
        "• ترجمه و خلاصه‌سازی\n"
        "• تحلیل و برنامه‌ریزی\n\n"
        "فرمان‌ها:\n/start شروع\n/help راهنما\n/clear پاک‌کردن سابقه همین گفتگو"
    )

async def clear_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update):
        return await deny(update)
    history[update.effective_chat.id].clear()
    await update.message.reply_text("سابقه گفتگوی جاری پاک شد.")

async def ask_gemini(chat_id: int, prompt: str) -> str:
    turns = list(history[chat_id])
    contents = []
    contents.append({"role": "user", "parts": [{"text": SYSTEM_PROMPT}]})
    contents.extend(turns)
    contents.append({"role": "user", "parts": [{"text": prompt}]})

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    params = {"key": GEMINI_API_KEY}
    payload = {
        "contents": contents,
        "generationConfig": {"temperature": 0.6, "maxOutputTokens": 2048}
    }
    async with httpx.AsyncClient(timeout=90) as client:
        response = await client.post(url, params=params, json=payload)
        response.raise_for_status()
        data = response.json()

    answer = data["candidates"][0]["content"]["parts"][0]["text"]
    history[chat_id].append({"role": "user", "parts": [{"text": prompt}]})
    history[chat_id].append({"role": "model", "parts": [{"text": answer}]})
    return answer

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update):
        return await deny(update)
    prompt = (update.message.text or "").strip()
    if not prompt:
        return
    status = await update.message.reply_text("در حال بررسی پرسش شما…")
    try:
        answer = await ask_gemini(update.effective_chat.id, prompt)
        # Telegram messages have a 4096-character limit.
        chunks = [answer[i:i+3900] for i in range(0, len(answer), 3900)]
        await status.edit_text(chunks[0] if chunks else "پاسخی دریافت نشد.")
        for chunk in chunks[1:]:
            await update.message.reply_text(chunk)
    except httpx.HTTPStatusError as exc:
        log.exception("Gemini HTTP error")
        await status.edit_text(f"خطا از سرویس هوش مصنوعی (HTTP {exc.response.status_code}). کلید و نام مدل را بررسی کنید.")
    except Exception:
        log.exception("Unexpected error")
        await status.edit_text("فعلاً پاسخ دریافت نشد. تنظیمات ربات را بررسی کنید و دوباره تلاش کنید.")

async def main():
    app = Application.builder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("clear", clear_cmd))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    log.info("Shakoor Ibrahim AI is starting")
    await app.initialize()
    await app.start()
    await app.updater.start_polling(drop_pending_updates=True)
    try:
        await asyncio.Event().wait()
    finally:
        await app.updater.stop()
        await app.stop()
        await app.shutdown()

if __name__ == "__main__":
    asyncio.run(main())
