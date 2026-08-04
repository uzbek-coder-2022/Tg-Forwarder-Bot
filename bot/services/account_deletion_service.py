"""`/delete_my_data` — barcha shaxsiy ma'lumotlarni butunlay va qaytarib bo'lmas o'chirish (2-taklif)."""
from __future__ import annotations

from datetime import datetime, timezone

from loguru import logger

from bot.db import crud
from bot.services import telethon_service
from bot.services.telethon_service import SessionInvalidError


async def delete_user_account(user_id: int) -> None:
    # 1) Avval faol Telethon sessiyasini to'g'ri yopamiz (Telegram tomonidan ham bekor bo'ladi)
    try:
        client = await telethon_service.get_user_client(user_id)
        await client.log_out()
    except SessionInvalidError:
        pass  # sessiya allaqachon yaroqsiz — o'tkazib yuboramiz
    except Exception:  # noqa: BLE001
        logger.exception(f"user_id={user_id}: log_out() bajarilmadi, baribir davom etamiz")
    finally:
        await telethon_service.disconnect_client(user_id)

    # 2) Bazadan butunlay o'chiramiz
    await crud.delete_all_user_data(user_id)
    await crud.log_activity(user_id, "account_deleted")

    # 3) Audit log — user_id'siz, faqat shaffoflik uchun (GDPR-uslubida)
    logger.info(f"[AUDIT] Foydalanuvchi o'z ma'lumotlarini o'chirdi. Sana: {datetime.now(timezone.utc).isoformat()}")