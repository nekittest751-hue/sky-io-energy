import html
import json
import logging
import os
import random
import re
import threading
import time
from pathlib import Path

import requests
import telebot
from telebot import types

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
DB_FILE = Path(os.getenv("DB_FILE", "users.json"))
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN is not set")
if not GROQ_API_KEY:
    raise RuntimeError("GROQ_API_KEY is not set")
if ADMIN_ID <= 0:
    raise RuntimeError("ADMIN_ID must be a positive Telegram user ID")

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s | %(levelname)s | %(message)s",
)
log = logging.getLogger("gold-nicks")
bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")
db_lock = threading.RLock()


def load_db():
    with db_lock:
        if not DB_FILE.exists():
            return {}
        try:
            with DB_FILE.open("r", encoding="utf-8") as file:
                data = json.load(file)
            return data if isinstance(data, dict) else {}
        except (json.JSONDecodeError, OSError) as exc:
            log.exception("Database read failed: %s", exc)
            return {}


def save_db(data):
    with db_lock:
        DB_FILE.parent.mkdir(parents=True, exist_ok=True)
        temp_file = DB_FILE.with_suffix(DB_FILE.suffix + ".tmp")
        with temp_file.open("w", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
            file.flush()
            os.fsync(file.fileno())
        temp_file.replace(DB_FILE)


def ensure_user(user_id):
    db = load_db()
    key = str(user_id)
    if key not in db:
        db[key] = {"free_used": False, "stars": 0, "payments": []}
        save_db(db)
    else:
        db[key].setdefault("free_used", False)
        db[key].setdefault("stars", 0)
        db[key].setdefault("payments", [])
    return db


def generate_nick():
    endpoint = "https://api.groq.com/openai/v1/chat/completions"
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}"}
    prompt = (
        "Придумай один короткий стильный игровой ник на английском. "
        "Только буквы A-Z, без цифр, пробелов и символов. Верни одно слово."
    )
    try:
        response = requests.post(
            endpoint,
            headers=headers,
            json={
                "model": GROQ_MODEL,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.9,
                "max_tokens": 20,
            },
            timeout=20,
        )
        response.raise_for_status()
        raw = response.json()["choices"][0]["message"]["content"].strip()
        match = re.search(r"[A-Za-z]{3,16}", raw)
        if match:
            return match.group(0).capitalize()
        log.warning("Groq returned text that did not match nickname rules")
    except Exception:
        log.exception("Groq nickname generation failed")
    return f"Player{random.randint(1000, 9999)}"


def send_nickname(chat_id, nick):
    safe_nick = html.escape(nick)
    bot.send_message(
        chat_id,
        f"✨ Твой ник:\n👤 <b>{safe_nick}</b>\n\n<i>Проверь его доступность самостоятельно.</i>",
    )


def main_menu(chat_id):
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("🎲 Сгенерировать ник", callback_data="gen_nick"))
    markup.add(types.InlineKeyboardButton("💳 Купить запрос (10⭐)", callback_data="buy_stars"))
    markup.add(types.InlineKeyboardButton("🆘 Поддержка", callback_data="support"))
    bot.send_message(chat_id, "Выбирай режим:", reply_markup=markup)


@bot.message_handler(commands=["start"])
def cmd_start(message):
    db = ensure_user(message.from_user.id)
    user = db[str(message.from_user.id)]
    if not user.get("welcome_sent"):
        bot.send_message(
            message.chat.id,
            "💎 Добро пожаловать в <b>GOLD NICKS</b>!\nУ тебя есть <b>1 бесплатный</b> запрос.",
        )
        user["welcome_sent"] = True
        save_db(db)
    else:
        bot.send_message(message.chat.id, f"💎 С возвращением!\nТвой баланс: {int(user.get('stars', 0))}⭐")
    main_menu(message.chat.id)


@bot.callback_query_handler(func=lambda call: call.data == "cancel_support")
def cancel_support(call):
    bot.clear_step_handler_by_chat_id(chat_id=call.message.chat.id)
    bot.answer_callback_query(call.id, "Отменено")
    bot.send_message(call.message.chat.id, "Диалог с поддержкой отменён.")


def process_support(message):
    if not message.text:
        bot.send_message(message.chat.id, "Отправь вопрос обычным текстовым сообщением.")
        return
    if message.text.startswith("/"):
        bot.send_message(message.chat.id, "Диалог отменён.")
        return
    username = f"@{message.from_user.username}" if message.from_user.username else "без username"
    try:
        bot.send_message(
            ADMIN_ID,
            f"🆘 <b>Поддержка</b>\nОт: {html.escape(username)}\nID: <code>{message.from_user.id}</code>\n\n{html.escape(message.text)}",
        )
        bot.send_message(message.chat.id, "✅ Сообщение отправлено админу. Жди ответа.")
    except Exception:
        log.exception("Could not forward support message")
        bot.send_message(message.chat.id, "❌ Не удалось отправить сообщение админу.")


@bot.callback_query_handler(func=lambda call: call.data == "support")
def support(call):
    bot.answer_callback_query(call.id)
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("🔙 Отмена", callback_data="cancel_support"))
    msg = bot.send_message(call.message.chat.id, "Напиши свой вопрос админу.", reply_markup=markup)
    bot.register_next_step_handler(msg, process_support)


@bot.callback_query_handler(func=lambda call: call.data == "gen_nick")
def generate_callback(call):
    bot.answer_callback_query(call.id)
    user_id = call.from_user.id
    db = ensure_user(user_id)
    user = db[str(user_id)]
    is_admin = user_id == ADMIN_ID

    if not is_admin:
        if not user.get("free_used", False):
            user["free_used"] = True
            save_db(db)
            status = "⏳ Генерируем твой бесплатный ник..."
        elif int(user.get("stars", 0)) >= 10:
            user["stars"] = int(user["stars"]) - 10
            save_db(db)
            status = "⏳ Списали 10⭐. Генерируем..."
        else:
            bot.answer_callback_query(call.id, "❌ Нет звёзд. Купи запрос.", show_alert=True)
            return
    else:
        status = "⏳ Генерируем ник (режим администратора)..."

    bot.send_message(call.message.chat.id, status)
    send_nickname(call.message.chat.id, generate_nick())


@bot.callback_query_handler(func=lambda call: call.data == "buy_stars")
def buy_stars(call):
    bot.answer_callback_query(call.id)
    prices = [types.LabeledPrice(label="1 генерация ника", amount=10)]
    bot.send_invoice(
        chat_id=call.message.chat.id,
        title="Запрос в GOLD NICKS",
        description="Одна генерация игрового ника",
        invoice_payload=f"gold_nicks_request:{call.from_user.id}",
        provider_token="",
        currency="XTR",
        prices=prices,
    )


@bot.pre_checkout_query_handler(func=lambda query: True)
def checkout(query):
    try:
        expected = f"gold_nicks_request:{query.from_user.id}"
        if query.invoice_payload != expected or query.currency != "XTR" or query.total_amount != 10:
            bot.answer_pre_checkout_query(query.id, ok=False, error_message="Некорректный счёт.")
            return
        bot.answer_pre_checkout_query(query.id, ok=True)
    except Exception:
        log.exception("Pre-checkout validation failed")
        bot.answer_pre_checkout_query(query.id, ok=False, error_message="Не удалось проверить оплату.")


@bot.message_handler(content_types=["successful_payment"])
def got_payment(message):
    payment = message.successful_payment
    if payment.currency != "XTR" or payment.total_amount != 10:
        log.error("Unexpected payment parameters from user %s", message.from_user.id)
        return
    db = ensure_user(message.from_user.id)
    user = db[str(message.from_user.id)]
    charge_id = payment.telegram_payment_charge_id
    if charge_id in user["payments"]:
        log.warning("Duplicate payment update ignored: %s", charge_id)
        return
    user["stars"] = int(user.get("stars", 0)) + 10
    user["payments"].append(charge_id)
    save_db(db)
    bot.send_message(message.chat.id, "✅ Оплата прошла! Начислено 10⭐.")


@bot.message_handler(commands=["balance"])
def balance(message):
    db = ensure_user(message.from_user.id)
    user = db[str(message.from_user.id)]
    bot.send_message(message.chat.id, f"Твой баланс: {int(user.get('stars', 0))}⭐")


if __name__ == "__main__":
    log.info("GOLD NICKS starting")
    while True:
        try:
            bot.remove_webhook()
            bot.infinity_polling(timeout=30, long_polling_timeout=25, skip_pending=True)
        except Exception:
            log.exception("Polling crashed; retrying in 5 seconds")
            time.sleep(5)
