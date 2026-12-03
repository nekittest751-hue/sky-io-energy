import os

from flask import Flask, abort, request
import telebot

from bot import bot, log

app = Flask(__name__)
WEBHOOK_PATH = "/telegram"
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "").strip()


@app.get("/")
def index():
    return {"service": "GOLD NICKS", "status": "ok"}, 200


@app.get("/health")
def health():
    return {"status": "healthy"}, 200


@app.post(WEBHOOK_PATH)
def telegram_webhook():
    if WEBHOOK_SECRET and request.headers.get("X-Telegram-Bot-Api-Secret-Token") != WEBHOOK_SECRET:
        abort(403)
    try:
        update = telebot.types.Update.de_json(request.get_data(as_text=True))
        bot.process_new_updates([update])
    except Exception:
        log.exception("Failed to process Telegram webhook update")
        return {"ok": False}, 500
    return {"ok": True}, 200


def configure_webhook():
    base_url = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")
    if not base_url:
        log.error("RENDER_EXTERNAL_URL is missing; Telegram webhook was not configured")
        return
    try:
        bot.set_webhook(
            url=base_url + WEBHOOK_PATH,
            secret_token=WEBHOOK_SECRET or None,
            drop_pending_updates=False,
        )
        log.info("Telegram webhook configured")
    except Exception:
        log.exception("Could not configure Telegram webhook")


configure_webhook()
