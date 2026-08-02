"""
Adminlarga push-ogohlantirish (plan.md 6.4-bo'lim, 5-taklif).

Bir xil hodisa turi 10 daqiqada (ALERT_THROTTLE_SECONDS) faqat bir marta yuboriladi —
Redis'dagi `alert:<event_type>` kaliti TTL bilan spam'ning oldini oladi.
"""
from __future__ import annotations

from aiogram import Bot
from loguru import logger
from redis.asyncio import Redis

from bot.config import settings

_redis: Redis | None = None


def _get_redis() -> Redis:
    global _redis
    if _redis is None:
        _redis = Redis.from_url(settings.REDIS_URL)
    return _redis


async def notify(bot: Bot, event_type: str, text: str, severity: str = "warning") -> None:
    if not settings.ADMIN_ALERT_CHAT_ID:
        logger.debug(f"ADMIN_ALERT_CHAT_ID sozlanmagan, alert yuborilmadi: {event_type}")
        return

    redis = _get_redis()
    throttle_key = f"alert:{event_type}"
    already_sent = await redis.get(throttle_key)
    if already_sent:
        return  # oxirgi ALERT_THROTTLE_SECONDS ichida shu turdagi xabar allaqachon yuborilgan

    icon = "🚨" if severity == "critical" else "⚠️"
    try:
        await bot.send_message(settings.ADMIN_ALERT_CHAT_ID, f"{icon} {text}")
        await redis.set(throttle_key, "1", ex=settings.ALERT_THROTTLE_SECONDS)
    except Exception:  # noqa: BLE001
        logger.exception(f"Admin alert yuborishda xatolik: {event_type}")
