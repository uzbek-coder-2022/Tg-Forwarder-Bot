"""
Worker ichida foydalanuvchiga to'g'ridan-to'g'ri (bot orqali, "🤖 Menga yuborish"
rejimi) fayl/xabar yuborish uchun yagona aiogram Bot instansi.

Lokal Telegram Bot API server sozlangan bo'lsa (`BOT_API_SERVER_URL`), shu orqali
ulanadi — natijada 2GB gacha fayl yuborish imkoni bo'ladi (plan.md 15-bo'lim).

Diqqat: bu bot/main.py'dagi asosiy pollinig bot'dan ALOHIDA, yengil instans —
worker faqat xabar/fayl yuborish uchun ishlatadi, update qabul qilmaydi.
"""
from __future__ import annotations

from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer

from bot.config import settings

_bot: Bot | None = None


def get_bot() -> Bot:
    global _bot
    if _bot is None:
        session = None
        if settings.BOT_API_SERVER_URL:
            api_server = TelegramAPIServer.from_base(settings.BOT_API_SERVER_URL, is_local=True)
            session = AiohttpSession(api=api_server)
        _bot = Bot(token=settings.BOT_TOKEN, session=session)
    return _bot


async def close_bot() -> None:
    """Worker to'xtaganda (`WorkerSettings.on_shutdown`) chaqiriladi — ulanishni toza yopadi."""
    global _bot
    if _bot is not None:
        await _bot.session.close()
        _bot = None