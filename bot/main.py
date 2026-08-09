"""
Bot kirish nuqtasi.

Polling rejimida ishlaydi (webhook emas — 10-taklif, aniq arxitektura qarori).
Katta fayllar (2GB gacha) uchun lokal Bot API server (BOT_API_SERVER_URL) ulanadi,
agar sozlangan bo'lsa.
"""
from __future__ import annotations

import asyncio

from aiogram import Bot, Dispatcher
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiogram.fsm.storage.redis import RedisStorage
from loguru import logger

from bot.config import settings
from bot.handlers import admin, common, errors, forwarding, help as help_handlers, my_tasks, registration, start
from bot.middlewares.access_control import AccessControlMiddleware
from bot.middlewares.rate_limit import RateLimitMiddleware
from bot.middlewares.registration_guard import RegistrationGuardMiddleware
from bot.middlewares.throttling import ThrottlingMiddleware


def _build_bot() -> Bot:
    session = None
    if settings.BOT_API_SERVER_URL:
        # Lokal Bot API server — 2GB gacha fayl yuklash imkonini beradi (15-bo'lim)
        api_server = TelegramAPIServer.from_base(settings.BOT_API_SERVER_URL, is_local=True)
        session = AiohttpSession(api=api_server)

    return Bot(token=settings.BOT_TOKEN, session=session)


def _build_dispatcher() -> Dispatcher:
    storage = RedisStorage.from_url(settings.REDIS_URL)
    dp = Dispatcher(storage=storage)

    # Middleware'lar — tartib muhim: access_control eng birinchi
    dp.update.outer_middleware(AccessControlMiddleware())
    dp.update.outer_middleware(ThrottlingMiddleware())
    dp.update.outer_middleware(RegistrationGuardMiddleware())
    dp.update.outer_middleware(RateLimitMiddleware())

    # Routerlar
    dp.include_router(start.router)
    dp.include_router(registration.router)
    dp.include_router(forwarding.router)
    dp.include_router(my_tasks.router)
    dp.include_router(admin.router)
    dp.include_router(help_handlers.router)
    dp.include_router(common.router)
    dp.include_router(errors.router)

    return dp


async def _notify_super_admin(bot: Bot, text: str) -> None:
    """Super adminga #notyf hashtag bilan xizmat xabarini yuborish (start/stop)."""
    admin_id = getattr(settings, "SUPER_ADMIN_ID", None)
    if not admin_id:
        logger.warning("SUPER_ADMIN_ID sozlanmagan — start/stop bildirishnomasi yuborilmadi")
        return
    try:
        await bot.send_message(admin_id, f"{text}\n\n#notyf")
    except Exception:  # noqa: BLE001
        logger.exception("Super adminga bildirishnoma yuborishda xatolik")


async def _on_startup(bot: Bot) -> None:
    logger.info("Bot ishga tushmoqda...")

    # Komandalar menyusi — adminlar uchun /admin, /admin_help, /setconfig alohida ko'rinadi
    try:
        from bot.utils.commands import sync_all_admin_commands

        await sync_all_admin_commands(bot)
    except Exception:  # noqa: BLE001
        logger.exception("Komandalar menyusini sozlashda xatolik — davom etamiz")

    # Startup reconciliation — running tasklarni Redis bilan solishtirish (6B.5-bo'lim)
    try:
        from arq import create_pool
        from arq.connections import RedisSettings as ArqRedisSettings

        from bot.services import cleanup_service

        pool = await create_pool(ArqRedisSettings.from_dsn(settings.REDIS_URL))
        try:
            removed = await cleanup_service.remove_orphan_dirs()
            requeued = await cleanup_service.reconcile_running_tasks(pool)
            logger.info(f"Startup tozalash: {removed} papka o'chirildi, {requeued} task qayta navbatga qo'yildi")
        finally:
            await pool.aclose()
    except Exception:  # noqa: BLE001
        logger.exception("Startup reconciliation muvaffaqiyatsiz — davom etamiz")

    logger.info("Bot muvaffaqiyatli ishga tushdi (polling rejimida).")

    await _notify_super_admin(bot, "✅ Bot ishga tushdi.")


async def _on_shutdown(bot: Bot) -> None:
    logger.info("Bot to'xtatilmoqda...")

    await _notify_super_admin(bot, "🛑 Bot to'xtatildi.")


async def main() -> None:
    logger.add(f"{settings.LOG_DIR}/bot.log", level=settings.LOG_LEVEL, rotation="10 MB", retention="14 days")

    bot = _build_bot()
    dp = _build_dispatcher()
    dp.startup.register(_on_startup)
    dp.shutdown.register(_on_shutdown)

    await bot.delete_webhook(drop_pending_updates=True)  # webhook ishlatilmaydi — faqat polling
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())