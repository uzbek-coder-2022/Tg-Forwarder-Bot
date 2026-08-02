"""
Kunlik task-yaratish limiti (2-round 1-taklif).

`max_concurrent_tasks_per_user`dan farqli — bu kun davomida jami nechta
YANGI task yaratilishini cheklaydi (task tasdiqlash bosqichida tekshiriladi).
"""
from __future__ import annotations

from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, TelegramObject

from bot.config import settings
from bot.db import crud


class RateLimitMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if isinstance(event, CallbackQuery) and event.data == "task:confirm:start":
            count_today = await crud.count_tasks_created_today(event.from_user.id)
            if count_today >= settings.MAX_TASKS_PER_DAY:
                await event.answer(
                    f"⏳ Siz bugungi kunlik limitingizga ({settings.MAX_TASKS_PER_DAY} ta) yetdingiz. "
                    "Ertaga qaytadan urinib ko'ring yoki adminga murojaat qiling.",
                    show_alert=True,
                )
                return None
        return await handler(event, data)
