"""Global xatoliklarni ushlash — foydalanuvchiga tushunarli xabar, adminga push-alert (5-taklif)."""
from __future__ import annotations

from aiogram import Bot, Router
from aiogram.types import ErrorEvent
from loguru import logger

from bot.services import alert_service

router = Router(name="errors")


@router.error()
async def handle_global_error(event: ErrorEvent, bot: Bot):
    logger.exception(f"Kutilmagan xatolik: {event.exception}")

    await alert_service.notify(
        bot,
        event_type="unhandled_exception",
        text=f"Botda kutilmagan xatolik yuz berdi: {type(event.exception).__name__}: {event.exception}",
        severity="critical",
    )

    update = event.update
    if update.message:
        await update.message.answer("😔 Kutilmagan xatolik yuz berdi. Iltimos, keyinroq qaytadan urinib ko'ring.")
    elif update.callback_query:
        await update.callback_query.answer("😔 Xatolik yuz berdi.", show_alert=True)
