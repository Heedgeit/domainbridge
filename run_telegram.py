"""Run the Telegram companion on the same computer as the web app (they share runs/domainbridge.db). Free, no hosting needed:
    python run_telegram.py
It delivers study-buddy invitations and session reminders, and posts the weekly prompt in community groups."""
from build import build_engine
from channels.telegram import TelegramBot
from core import config

if not config.TELEGRAM_BOT_TOKEN:
    raise SystemExit("Set TELEGRAM_BOT_TOKEN in .env first (create a bot with @BotFather in Telegram).")
TelegramBot(config.TELEGRAM_BOT_TOKEN, build_engine()).run_polling()
