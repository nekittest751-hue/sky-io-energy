import importlib.util
import os
import sys
import json
from pathlib import Path

import requests

print("=" * 54)
print(" GOLD NICKS | SYSTEM DIAGNOSTICS")
print("=" * 54)

def result(label, ok, detail):
    print(f"[{' OK ' if ok else 'FAIL'}] {label}: {detail}")

result("Python", sys.version_info >= (3, 10), sys.version.split()[0])
for package in ("telebot", "requests"):
    ok = importlib.util.find_spec(package) is not None
    result(f"Dependency {package}", ok, "installed" if ok else "missing")

token = os.getenv("BOT_TOKEN", "").strip()
groq_key = os.getenv("GROQ_API_KEY", "").strip()
admin_id = os.getenv("ADMIN_ID", "").strip()
result("BOT_TOKEN", bool(token), "configured" if token else "not configured")
result("GROQ_API_KEY", bool(groq_key), "configured" if groq_key else "not configured")
result("ADMIN_ID", admin_id.isdigit() and int(admin_id) > 0, "valid" if admin_id.isdigit() and int(admin_id) > 0 else "missing/invalid")

if token:
    try:
        response = requests.get(f"https://api.telegram.org/bot{token}/getMe", timeout=12)
        data = response.json()
        result("Telegram API", response.ok and data.get("ok", False),
               f"bot @{data.get('result', {}).get('username', 'unknown')}" if data.get("ok") else f"HTTP {response.status_code}")
    except Exception as exc:
        result("Telegram API", False, type(exc).__name__)

if groq_key:
    try:
        response = requests.get(
            "https://api.groq.com/openai/v1/models",
            headers={"Authorization": f"Bearer {groq_key}"},
            timeout=12,
        )
        result("Groq API", response.ok, f"HTTP {response.status_code}")
    except Exception as exc:
        result("Groq API", False, type(exc).__name__)

db_path = Path(os.getenv("DB_FILE", "users.json"))
try:
    if db_path.exists():
        with db_path.open(encoding="utf-8") as file:
            parsed = json.load(file)
        result("JSON database", isinstance(parsed, dict), f"{len(parsed)} users")
    else:
        result("JSON database", True, "will be created on first run")
except Exception as exc:
    result("JSON database", False, type(exc).__name__)

print("-" * 54)
print("Diagnostics complete. Never paste secret values into logs.")
