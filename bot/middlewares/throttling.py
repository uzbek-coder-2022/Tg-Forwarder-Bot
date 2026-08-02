"""Umumiy xabar yuborish tezligini cheklovchi (anti-spam) middleware."""
from __future__ import annotations

import time
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

_last_seen: dict[int, float] = {}
_MIN_INTERVAL_SECONDS = 0.5


class ThrottlingMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        if user is not None:
            now = time.monotonic()
            last = _last_seen.get(user.id, 0)
            if now - last < _MIN_INTERVAL_SECONDS:
                return None
            _last_seen[user.id] = now
        return await handler(event, data)
