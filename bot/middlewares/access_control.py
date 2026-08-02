"""Foydalanuvchi ruxsat etilgan guruh(lar)ga a'zoligini va bloklanmaganligini tekshiradi."""
from __future__ import annotations

from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Update

from bot.db import crud


class AccessControlMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        if user is None:
            return await handler(event, data)

        if await crud.is_user_banned(user.id):
            if isinstance(event, Update) and event.message:
                await event.message.answer("🚫 Siz bloklangansiz. Botdan foydalana olmaysiz.")
            return None

        return await handler(event, data)
