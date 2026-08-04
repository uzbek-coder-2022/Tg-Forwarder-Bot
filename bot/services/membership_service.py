"""Foydalanuvchining manba kanalga real a'zoligini tekshirish (3.3-bo'lim)."""
from __future__ import annotations

from telethon import TelegramClient
from telethon.errors import ChannelPrivateError, UsernameNotOccupiedError


class NotAMemberError(Exception):
    """Foydalanuvchi ushbu kanalga a'zo emas — ko'chirish mumkin emas."""


async def check_source_access(client: TelegramClient, source_chat_id: int | str) -> None:
    """
    Foydalanuvchi sessiyasi orqali manba kanalga kirish mumkinligini tekshiradi.
    Muvaffaqiyatsiz bo'lsa NotAMemberError chiqaradi (aniq, foydalanuvchiga tushunarli sabab bilan).
    """
    try:
        entity = await client.get_entity(source_chat_id)
        # Bitta xabarni o'qishga urinish orqali haqiqiy kirish huquqini tekshiramiz
        async for _ in client.iter_messages(entity, limit=1):
            break
    except (ChannelPrivateError, UsernameNotOccupiedError, ValueError) as exc:
        raise NotAMemberError(
            "Siz ushbu kanalga a'zo emassiz. Ochiq bo'lmagan kanaldan xabar ko'chirish uchun "
            "avval o'sha kanalga a'zo bo'lishingiz kerak."
        ) from exc


async def check_target_write_access(client: TelegramClient, target_chat_id: int | str) -> None:
    """Maqsad kanal/guruhga yozish huquqi borligini tekshiradi."""
    try:
        entity = await client.get_entity(target_chat_id)

        # O'zimizning huquqlarimizni va participant holatini tekshiramiz
        permissions = await client.get_permissions(entity)

        is_admin_or_creator = False
        if permissions:
            # Agar admin yoki creator bo'lsa, ruxsat beramiz
            if getattr(permissions, 'is_admin', False) or getattr(permissions, 'is_creator', False):
                is_admin_or_creator = True
            # Agar post yozish huquqi ochiq bo'lsa
            elif getattr(permissions, 'post_messages', False):
                is_admin_or_creator = True

        # Agar yuqoridagilarning birortasi ham tasdiqlanmasa, yana bir marta participant statusini tekshiramiz
        if not is_admin_or_creator:
            me = await client.get_me()
            participant = await client.get_permissions(entity, me)
            if participant and (getattr(participant, 'is_admin', False) or getattr(participant, 'is_creator', False)):
                is_admin_or_creator = True

        if not is_admin_or_creator:
            raise NotAMemberError("Siz ushbu maqsad kanalga/guruhga xabar yozish huquqiga ega emassiz.")

    except (ChannelPrivateError, UsernameNotOccupiedError, ValueError) as exc:
        raise NotAMemberError("Maqsad kanal/guruh topilmadi yoki unga kirish imkoni yo'q.") from exc