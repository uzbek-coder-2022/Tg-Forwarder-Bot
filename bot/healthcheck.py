"""Docker HEALTHCHECK uchun — DB va Redis ulanishini haqiqatan tekshiradi (14.4-bo'lim, 6-taklif)."""
from __future__ import annotations

import asyncio
import sys

from redis.asyncio import Redis
from sqlalchemy import text

from bot.config import settings
from bot.db.database import engine


async def check() -> bool:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        return False

    try:
        redis = Redis.from_url(settings.REDIS_URL)
        pong = await redis.ping()
        await redis.aclose()
        if not pong:
            return False
    except Exception:
        return False

    return True


if __name__ == "__main__":
    ok = asyncio.run(check())
    sys.exit(0 if ok else 1)
