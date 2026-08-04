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
        permissions = await client.get_permissions(entity)

        # permissions None bo'lishi ehtimoliga qarshi xavfsizlik tekshiruvi
        if not permissions or (
                not getattr(permissions, 'post_messages', False) and not getattr(permissions, 'is_admin', False)):
            raise NotAMemberError("Siz ushbu maqsad kanalga/guruhga xabar yozish huquqiga ega emassiz.")

    except (ChannelPrivateError, UsernameNotOccupiedError, ValueError) as exc:
        raise NotAMemberError("Maqsad kanal/guruh topilmadi yoki unga kirish imkoni yo'q.") from exc