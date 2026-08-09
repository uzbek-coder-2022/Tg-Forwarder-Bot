"""
Bot komandalar menyusi ("/" tugmasi bosilganda chiqadigan ro'yxat).

aiogram'ning `BotCommandScope` funksiyasi orqali — admin bo'lmagan foydalanuvchiga
`/admin`, `/admin_help`, `/setconfig` umuman ko'rinmaydi, faqat adminlarga ko'rinadi.
Scope har bir chat (user_id) uchun alohida o'rnatiladi (`BotCommandScopeChat`).
"""
from __future__ import annotations

from aiogram import Bot
from aiogram.types import (
    BotCommand,
    BotCommandScopeAllGroupChats,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeChat,
    BotCommandScopeDefault,
)
from loguru import logger

from bot.db import crud

DEFAULT_COMMANDS = [
    BotCommand(command="start", description="🏠 Botni ishga tushirish / asosiy menyu"),
    BotCommand(command="help", description="📖 Foydalanuvchi qo'llanmasi"),
    BotCommand(command="mytasks", description="📋 Mening vazifalarim"),
    BotCommand(command="delete_my_data", description="🗑 Ma'lumotlarimni butunlay o'chirish"),
    BotCommand(command="cancel", description="❌ Joriy amalni bekor qilish"),
]

ADMIN_ONLY_COMMANDS = [
    BotCommand(command="admin", description="🛠 Admin panel"),
    BotCommand(command="admin_help", description="🛠 Admin qo'llanmasi"),
    BotCommand(command="setconfig", description="⚙️ Sozlamani o'zgartirish"),
]


async def set_default_commands(bot: Bot) -> None:
    """
    Standart komandalar ro'yxati — FAQAT shaxsiy chatlarda ko'rinadi.

    `BotCommandScopeDefault` barcha chat turlariga (shu jumladan guruhlarga) tarqaladi,
    shuning uchun uni ishlatmaymiz. `BotCommandScopeAllPrivateChats` orqali faqat
    foydalanuvchi botga shaxsiy yozganda "/" menyusi chiqadi. Guruhlar uchun bo'sh
    ro'yxat va umumiy Default scope ham tozalanadi — aks holda eski/tarqalgan
    komandalar guruhlarda ko'rinishda qolib ketishi mumkin.
    """
    await bot.set_my_commands(DEFAULT_COMMANDS, scope=BotCommandScopeAllPrivateChats())
    await bot.delete_my_commands(scope=BotCommandScopeAllGroupChats())
    await bot.delete_my_commands(scope=BotCommandScopeDefault())


async def set_admin_commands(bot: Bot, user_id: int) -> None:
    """Faqat shu user_id uchun — standart + admin komandalar birga (scope to'liq almashtiradi)."""
    await bot.set_my_commands(
        DEFAULT_COMMANDS + ADMIN_ONLY_COMMANDS,
        scope=BotCommandScopeChat(chat_id=user_id),
    )


async def clear_admin_commands(bot: Bot, user_id: int) -> None:
    """Admin huquqi olib qo'yilganda — shu chat uchun scope o'chiriladi, standart menyuga qaytadi."""
    await bot.delete_my_commands(scope=BotCommandScopeChat(chat_id=user_id))


async def sync_all_admin_commands(bot: Bot) -> None:
    """Bot ishga tushganda — barcha joriy adminlar uchun komandalar menyusini yangilaydi."""
    await set_default_commands(bot)
    admin_ids = await crud.list_admin_ids()
    for user_id in admin_ids:
        try:
            await set_admin_commands(bot, user_id)
        except Exception:  # noqa: BLE001 — masalan admin hali botga /start bosmagan bo'lishi mumkin
            logger.debug(f"user_id={user_id} uchun admin komandalarini o'rnatib bo'lmadi (hali chat yo'q bo'lishi mumkin)")
    logger.info(f"Komandalar menyusi yangilandi: {len(admin_ids)} ta admin uchun")