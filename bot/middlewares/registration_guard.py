"""Ro'yxatdan o'tmagan foydalanuvchi task yaratishga urinsa, ro'yxatdan o'tishga yo'naltiradi."""
from __future__ import annotations

from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, TelegramObject

from bot.db import crud

_PROTECTED_PREFIXES = ("task:",)


class RegistrationGuardMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if isinstance(event, CallbackQuery) and event.data and event.data.startswith(_PROTECTED_PREFIXES):
            user = await crud.get_or_create_user(event.from_user.id, event.from_user.username, event.from_user.full_name)
            if not user.is_registered:
                await event.answer("⚠️ Avval ro'yxatdan o'ting: /start", show_alert=True)
                return None
        return await handler(event, data)
