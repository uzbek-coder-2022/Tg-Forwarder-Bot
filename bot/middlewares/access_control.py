"""
Kirish nazorati (Access Control) — 3.1-bo'lim.

Qoida (foydalanuvchi talabi bo'yicha): bot FAQAT super admin tomonidan
ongli ravishda faollashtirilgan (belgilagan) guruh a'zolari uchun ishlaydi.
Hali birorta guruh faollashtirilmagan bo'lsa — botdan FAQAT super admin
(va admin panel orqali qo'shilgan boshqa adminlar) foydalana oladi, boshqa
hech kim emas.

Tekshiruv tartibi:
1. Bloklangan foydalanuvchi — har doim rad etiladi.
2. Admin (super_admin yoki qo'shilgan admin) — har doim ruxsat (guruh talab qilinmaydi).
3. Oddiy foydalanuvchi — kamida bitta FAOL (`is_active=True`) guruhga a'zo bo'lishi shart;
   aks holda (yoki hali birorta guruh faollashtirilmagan bo'lsa) rad etiladi.

Performance: guruh a'zoligi tekshiruvi Telegram API chaqiruvini talab qiladi
(`bot.get_chat_member`), shuning uchun natija foydalanuvchi bo'yicha qisqa
muddat (5 daqiqa) keshlanadi — har bir xabarda qayta so'ralmaydi.
"""
from __future__ import annotations

from typing import Any, Awaitable, Callable

from aiogram import Bot, BaseMiddleware
from aiogram.exceptions import TelegramAPIError
from aiogram.types import TelegramObject, Update
from cachetools import TTLCache

from bot.db import crud

_membership_cache: TTLCache[int, bool] = TTLCache(maxsize=10_000, ttl=300)  # 5 daqiqa


def _is_private_message(event: TelegramObject) -> bool:
    """
    Xatolik matnlarini FAQAT foydalanuvchi bilan shaxsiy (1:1) chatda yuborish kerak.
    Guruh/kanal ichida yozilgan xabarga javob berilsa, bu xatolik hammaga ko'rinadi
    va guruhni chalkashtirib yuboradi — shuning uchun guruh/kanal chatlarida hech
    qanday xabar yuborilmaydi (jim rad etiladi).
    """
    return (
        isinstance(event, Update)
        and event.message is not None
        and event.message.chat.type == "private"
    )

NOT_IN_ALLOWED_GROUP_TEXT = (
    "🚫 Bu botdan foydalanish uchun avval super admin belgilagan guruhga a'zo bo'lishingiz kerak.\n\n"
    "Agar guruh havolasini bilmasangiz, admin bilan bog'laning."
)
BOT_NOT_CONFIGURED_TEXT = (
    "🚫 Bot hozircha faqat super admin uchun ishlaydi — hali birorta guruh faollashtirilmagan.\n\n"
    "Iltimos keyinroq qaytadan urinib ko'ring yoki admin bilan bog'laning."
)


async def _is_member_of_any_active_group(bot: Bot, user_id: int) -> bool:
    cached = _membership_cache.get(user_id)
    if cached is not None:
        return cached

    group_ids = await crud.list_active_group_ids()
    if not group_ids:
        _membership_cache[user_id] = False
        return False

    for group_id in group_ids:
        try:
            member = await bot.get_chat_member(group_id, user_id)
        except TelegramAPIError:
            # Bot o'sha guruhda endi yo'q, yoki foydalanuvchi topilmadi — keyingi guruhni tekshiramiz
            continue
        if member.status in ("member", "administrator", "creator"):
            _membership_cache[user_id] = True
            return True

    _membership_cache[user_id] = False
    return False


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

        # Botning o'z guruh-a'zoligi haqidagi hodisalari (my_chat_member) — bular aynan
        # guruhlar ro'yxatini shakllantirish uchun kerak, shuning uchun gate qilinmaydi.
        if isinstance(event, Update) and event.my_chat_member is not None:
            return await handler(event, data)

        if await crud.is_user_banned(user.id):
            if _is_private_message(event):
                await event.message.answer("🚫 Siz bloklangansiz. Botdan foydalana olmaysiz.")
            return None

        if await crud.is_admin(user.id):
            # Super admin va admin panel orqali qo'shilgan adminlar — guruh talab qilinmaydi
            return await handler(event, data)

        bot = data.get("bot")
        if bot is None:
            # Kutilmagan holat — xavfsizlik nuqtai nazaridan fail-open emas, fail-closed
            return None

        group_ids = await crud.list_active_group_ids()
        if not group_ids:
            if _is_private_message(event):
                await event.message.answer(BOT_NOT_CONFIGURED_TEXT)
            elif isinstance(event, Update) and event.callback_query:
                await event.callback_query.answer(BOT_NOT_CONFIGURED_TEXT, show_alert=True)
            return None

        if not await _is_member_of_any_active_group(bot, user.id):
            if _is_private_message(event):
                await event.message.answer(NOT_IN_ALLOWED_GROUP_TEXT)
            elif isinstance(event, Update) and event.callback_query:
                await event.callback_query.answer(NOT_IN_ALLOWED_GROUP_TEXT, show_alert=True)
            return None

        return await handler(event, data)