"""
Telethon client pool va sessiya boshqaruvi.

- Har bir foydalanuvchi uchun alohida client, TTL-cache orqali boshqariladi
  (uzoq ishlatilmagan clientlar avtomatik disconnect qilinadi — 12-bo'lim, 1-band).
- Sessiya bloklanish/yaroqsizlik holatlari shu yerda ushlanadi (plan.md 6-bo'lim).
"""
from __future__ import annotations

import asyncio
import random
import time
from datetime import datetime, timezone

from cachetools import TTLCache
from loguru import logger
from telethon import TelegramClient
from telethon.errors import (
    AuthKeyUnregisteredError,
    PhoneNumberBannedError,
    SessionRevokedError,
    UserDeactivatedBanError,
    UserDeactivatedError,
)
from telethon.sessions import StringSession

from bot.db import crud

_client_cache: TTLCache[int, TelegramClient] = TTLCache(maxsize=256, ttl=600)  # 10 daqiqa TTL

# Har bir foydalanuvchi uchun alohida lock — get_user_client bir vaqtda
# bir necha marta chaqirilganda (masalan, parallel task'lar tomonidan) bitta
# foydalanuvchi uchun bir nechta Telethon ulanishi baravariga ochilib
# ketishining oldini oladi.
_client_locks: dict[int, asyncio.Lock] = {}


def _get_client_lock(user_id: int) -> asyncio.Lock:
    lock = _client_locks.get(user_id)
    if lock is None:
        lock = asyncio.Lock()
        _client_locks[user_id] = lock
    return lock


class SessionInvalidError(Exception):
    """Sessiya bekor qilingan/yaroqsiz — foydalanuvchi qaytadan ro'yxatdan o'tishi kerak."""


class AccountBannedError(Exception):
    """Telegram akkaunt butunlay bloklangan — qayta ro'yxatdan o'tish taklif qilinmaydi."""


# Turli "qurilma" profillari — har bir login boshqa profil bilan amalga oshiriladi,
# shunda Telegram nazarida barcha login'lar bir xil "qurilma"dan kelayotgandek
# ko'rinmaydi (bitta api_id orqali ko'plab akkaunt login qilinganda anti-abuse
# tizimini keraksiz "shubhali" deb belgilashini kamaytiradi).
_DEVICE_PROFILES = [
    {"device_model": "Samsung Galaxy S23", "system_version": "Android 14", "app_version": "10.14.0"},
    {"device_model": "Samsung Galaxy A54", "system_version": "Android 13", "app_version": "10.13.2"},
    {"device_model": "Xiaomi Redmi Note 12", "system_version": "Android 13", "app_version": "10.12.0"},
    {"device_model": "iPhone 13", "system_version": "iOS 17.4", "app_version": "10.9.2"},
    {"device_model": "iPhone 14 Pro", "system_version": "iOS 17.5", "app_version": "10.10.0"},
    {"device_model": "Google Pixel 7", "system_version": "Android 14", "app_version": "10.14.0"},
]
_LANG_CODES = ["uz", "ru", "en"]

# Login urinishlari orasidagi minimal vaqt (soniyada). Bitta api_id orqali
# ko'plab telefon raqamlari juda tez ketma-ket login qilinishi Telegram
# tomonidan "userbot/ommaviy login" xatti-harakati sifatida baholanib,
# kodlar sun'iy ravishda tezroq bekor qilinishiga sabab bo'lishi mumkin.
_MIN_LOGIN_INTERVAL_SECONDS = 5.0

_login_throttle_lock = asyncio.Lock()
_last_login_started_at = 0.0


async def _throttle_login() -> None:
    """Ketma-ket login urinishlari orasida minimal interval'ni ta'minlaydi."""
    global _last_login_started_at
    async with _login_throttle_lock:
        now = time.monotonic()
        wait_for = _MIN_LOGIN_INTERVAL_SECONDS - (now - _last_login_started_at)
        if wait_for > 0:
            await asyncio.sleep(wait_for)
        _last_login_started_at = time.monotonic()


async def create_client_for_login(api_id: int, api_hash: str) -> TelegramClient:
    """Ro'yxatdan o'tish (login) jarayoni uchun vaqtinchalik, bo'sh sessiyali client."""
    await _throttle_login()

    profile = random.choice(_DEVICE_PROFILES)
    client = TelegramClient(
        StringSession(),
        api_id,
        api_hash,
        device_model=profile["device_model"],
        system_version=profile["system_version"],
        app_version=profile["app_version"],
        lang_code=random.choice(_LANG_CODES),
        system_lang_code="uz",
    )
    await client.connect()
    return client


async def get_user_client(user_id: int) -> TelegramClient:
    """
    Bazadagi shifrlangan ma'lumotlar asosida foydalanuvchi uchun tayyor,
    avtorizatsiyadan o'tgan Telethon client qaytaradi (yoki cache'dan).
    """
    cached = _client_cache.get(user_id)
    if cached is not None and cached.is_connected():
        return cached

    async with _get_client_lock(user_id):
        # Lock ichida qayta tekshiramiz — biz kutayotgan vaqtda boshqa
        # chaqiruv allaqachon client yaratgan/cache'lagan bo'lishi mumkin.
        cached = _client_cache.get(user_id)
        if cached is not None and cached.is_connected():
            return cached

        creds = await crud.get_decrypted_credentials(user_id)
        if creds is None or not creds["is_session_valid"] or not creds["session_string"]:
            raise SessionInvalidError(f"user_id={user_id} uchun yaroqli sessiya topilmadi")

        client = TelegramClient(StringSession(creds["session_string"]), creds["api_id"], creds["api_hash"])
        await client.connect()
        _client_cache[user_id] = client
        return client


async def health_check(user_id: int) -> bool:
    """
    Har bir task boshlanishidan oldin chaqiriladi (6.3-bo'lim).
    Sessiya endi amal qilmasa — bazani darhol yangilaydi va False qaytaradi.
    """
    try:
        client = await get_user_client(user_id)
        authorized = await client.is_user_authorized()
    except SessionInvalidError:
        return False
    except (AuthKeyUnregisteredError, SessionRevokedError):
        await crud.mark_session_invalid(user_id)
        return False

    if not authorized:
        await crud.mark_session_invalid(user_id)
        return False

    return True


async def disconnect_client(user_id: int) -> None:
    client = _client_cache.pop(user_id, None)
    if client is not None:
        await client.disconnect()


async def handle_telethon_error(user_id: int, exc: Exception) -> str:
    """
    Sessiya bilan bog'liq xatoliklarni markazlashtirilgan tarzda ushlaydi (6.1-bo'lim).
    Qaytadi: xato sababi (task.failure_reason'ga yoziladigan qisqa kod).
    """
    if isinstance(exc, (AuthKeyUnregisteredError, SessionRevokedError)):
        await crud.mark_session_invalid(user_id)
        await disconnect_client(user_id)
        logger.warning(f"user_id={user_id}: sessiya bekor qilindi ({type(exc).__name__})")
        return "session_revoked"

    if isinstance(exc, (UserDeactivatedError, UserDeactivatedBanError)):
        await crud.set_user_banned(user_id, True)
        await disconnect_client(user_id)
        logger.error(f"user_id={user_id}: akkaunt Telegram tomonidan bloklangan")
        return "account_banned"

    if isinstance(exc, PhoneNumberBannedError):
        logger.error(f"user_id={user_id}: telefon raqami ban qilingan")
        return "phone_banned"

    logger.exception(f"user_id={user_id}: kutilmagan Telethon xatosi")
    return "unknown_error"