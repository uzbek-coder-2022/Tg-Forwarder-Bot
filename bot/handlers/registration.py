"""
Ro'yxatdan o'tish FSM oqimi (3.2-bo'lim).

Xavfsizlik qoidasi: har bir maxfiy xabar (api_hash, telefon, kod, 2FA parol)
bot tomonidan o'qib olingach DARHOL o'chiriladi. 2FA parol esa bazaga umuman
yozilmaydi — faqat shu handler ichida, RAM'da bir martalik ishlatiladi.

Concurrency qoidasi: bitta foydalanuvchi uchun registratsiya bosqichlari
(_user_locks orqali) ketma-ket bajariladi. Bu Telegram'ning "har bir yangi
send_code_request avvalgi kodni bekor qiladi" xatti-harakati sababli, ikki
marta ketma-ket/parallel so'rov yuborilganda kod-loop hosil bo'lishining
oldini oladi (masalan, foydalanuvchi tugmani/xabarni ikki marta bosganda
yoki Telegram xabarni takror yetkazganda).
"""
from __future__ import annotations

import asyncio

from aiogram import Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from loguru import logger
from telethon.errors import (
    FloodWaitError,
    PasswordHashInvalidError,
    PhoneCodeExpiredError,
    PhoneCodeInvalidError,
    PhoneNumberBannedError,
    PhoneNumberInvalidError,
    SessionPasswordNeededError,
)

from bot.db import crud
from bot.keyboards.inline import main_menu_kb
from bot.services import telethon_service
from bot.states.registration_states import RegistrationStates

router = Router(name="registration")

# Login jarayonidagi vaqtinchalik client'lar (FSM storage serializable bo'lmagani uchun)
_pending_clients: dict[int, "telethon_service.TelegramClient"] = {}

# Har bir foydalanuvchi uchun alohida lock — registratsiya bosqichlari
# (telefon -> kod -> 2FA) parallel/qayta-qayta ishga tushib ketmasligi uchun.
_user_locks: dict[int, asyncio.Lock] = {}

MAX_CODE_EXPIRED_RETRIES = 2  # shu sonidan ko'p sikl bo'lib ketmasligi uchun
MAX_INVALID_CODE_RETRIES = 3  # noto'g'ri kod ketma-ket necha marta kiritilishi mumkin


def _get_lock(user_id: int) -> asyncio.Lock:
    lock = _user_locks.get(user_id)
    if lock is None:
        lock = asyncio.Lock()
        _user_locks[user_id] = lock
    return lock


async def _safe_delete(message: Message) -> None:
    """Maxfiy xabarni chatdan o'chirishga urinadi — xatolik bo'lsa jim o'tkazib yuboriladi."""
    try:
        await message.delete()
    except TelegramBadRequest:
        pass


async def _discard_client(user_id: int) -> None:
    """
    Pending (login) client'ni dictionary'dan olib tashlaydi va ulanishni yopadi.

    Muhim: agar bu chaqirilmasa, eski Telethon ulanishi ochiq qolib ketadi va
    keyingi urinishda yangi client bilan bir vaqtda faol bo'lib qolishi mumkin
    — bu esa Telegram tomonidan yuborilgan kodlarni bir-birini bekor qilishiga
    (PhoneCodeExpiredError/Invalid loop) sabab bo'ladi.
    """
    client = _pending_clients.pop(user_id, None)
    if client is not None:
        try:
            await client.disconnect()
        except Exception:  # noqa: BLE001
            logger.exception(f"user_id={user_id}: pending client'ni uzishda xatolik")


@router.message(RegistrationStates.waiting_api_id)
async def process_api_id(message: Message, state: FSMContext):
    """
    Har bir foydalanuvchi o'zining shaxsiy api_id'sini (my.telegram.org'dan)
    kiritadi. MUHIM: bu qadam ataylab qo'shildi — barcha foydalanuvchilarni
    bitta umumiy (global) api_id bilan login qildirish Telegram tomonidan
    ommaviy/avtomatlashtirilgan faoliyat sifatida baholanadi va bu
    "kod muddati tugadi" xatoligini sun'iy ravishda tezlashtiradi.
    """
    user_id = message.from_user.id
    async with _get_lock(user_id):
        raw = (message.text or "").strip()
        await _safe_delete(message)

        if not raw.isdigit():
            await message.answer(
                "⚠️ api_id faqat raqamlardan iborat bo'lishi kerak.\n\n"
                "my.telegram.org saytiga o'z telefon raqamingiz bilan kiring, "
                "\"API development tools\" bo'limidan olingan <b>api_id</b>ni yuboring:",
                parse_mode="HTML",
            )
            return

        await state.update_data(api_id=int(raw))
        await message.answer(
            "✅ api_id qabul qilindi.\n\n"
            "Endi <b>api_hash</b>ni yuboring (my.telegram.org saytida api_id bilan bir joyda ko'rsatiladi, "
            "32 belgili harf-raqamli satr):",
            parse_mode="HTML",
        )
        await state.set_state(RegistrationStates.waiting_api_hash)


@router.message(RegistrationStates.waiting_api_hash)
async def process_api_hash(message: Message, state: FSMContext):
    user_id = message.from_user.id
    async with _get_lock(user_id):
        api_hash = (message.text or "").strip()
        await _safe_delete(message)

        if len(api_hash) != 32 or not all(c in "0123456789abcdefABCDEF" for c in api_hash):
            await message.answer(
                "⚠️ api_hash noto'g'ri ko'rinishda (32 belgili harf-raqamli satr bo'lishi kerak). "
                "Qaytadan yuboring:"
            )
            return

        await state.update_data(api_hash=api_hash)
        await message.answer(
            "📱 Endi telefon raqamingizni +XXXXXXXXXXX formatida yuboring:"
        )
        await state.set_state(RegistrationStates.waiting_phone)


@router.message(RegistrationStates.waiting_phone)
async def process_phone(message: Message, state: FSMContext):
    user_id = message.from_user.id
    async with _get_lock(user_id):
        phone = (message.text or "").strip()
        if not phone.startswith("+") or not phone[1:].isdigit():
            await message.answer("⚠️ Telefon raqami +XXXXXXXXXXX formatida bo'lishi kerak. Qaytadan yuboring:")
            return

        data = await state.get_data()
        api_id = data.get("api_id")
        api_hash = data.get("api_hash")

        if not api_id or not api_hash:
            # Bu holat yuz bermasligi kerak (FSM waiting_phone'dan oldin
            # waiting_api_id/waiting_api_hash'dan o'tadi), lekin himoya sifatida:
            await message.answer("⚠️ api_id/api_hash topilmadi. /start bilan qaytadan boshlang.")
            await state.clear()
            return

        await _safe_delete(message)

        # Agar oldingi (tugallanmagan) urinishdan qolgan client bo'lsa — avval
        # uni yopamiz. Aks holda eski va yangi ulanish bir vaqtda faol bo'lib,
        # Telegram yuborgan kodlar bir-birini bekor qilib, kod so'rash loop'ga
        # olib kelishi mumkin.
        await _discard_client(user_id)

        try:
            client = await telethon_service.create_client_for_login(api_id, api_hash)
            sent = await client.send_code_request(phone)
        except PhoneNumberInvalidError:
            await message.answer("❌ Telefon raqami noto'g'ri. /start bilan qaytadan boshlang.")
            await state.clear()
            return
        except PhoneNumberBannedError:
            await message.answer(
                "❌ Bu telefon raqami Telegram tomonidan ban qilingan. "
                "Boshqa raqam bilan /start orqali qaytadan urinib ko'ring."
            )
            await state.clear()
            return
        except FloodWaitError as e:
            minutes = max(1, e.seconds // 60)
            logger.warning(f"user_id={user_id}: FloodWait {e.seconds}s kod so'rashda")
            await message.answer(
                f"⏳ Telegram tomonidan vaqtinchalik cheklov qo'yildi. Iltimos ~{minutes} daqiqadan so'ng "
                "/start bilan qaytadan urinib ko'ring."
            )
            await state.clear()
            return

        await state.update_data(
            phone=phone,
            phone_code_hash=sent.phone_code_hash,
            code_expired_count=0,
            invalid_code_count=0,
        )
        _pending_clients[user_id] = client

        await message.answer("📩 Tasdiqlash kodi yuborildi. Kodni kiriting:")
        await state.set_state(RegistrationStates.waiting_code)


@router.message(RegistrationStates.waiting_code)
async def process_code(message: Message, state: FSMContext):
    user_id = message.from_user.id
    async with _get_lock(user_id):
        code = (message.text or "").strip()
        await _safe_delete(message)

        data = await state.get_data()
        client = _pending_clients.get(user_id)
        if client is None:
            await message.answer("⚠️ Sessiya muddati tugadi. /start bilan qaytadan boshlang.")
            await state.clear()
            return

        try:
            await client.sign_in(phone=data["phone"], code=code, phone_code_hash=data["phone_code_hash"])
        except SessionPasswordNeededError:
            await message.answer(
                "🔐 Sizda 2 bosqichli tasdiqlash (2FA) yoqilgan. Parolni kiriting:"
            )
            await state.set_state(RegistrationStates.waiting_2fa_password)
            return
        except PhoneCodeInvalidError:
            invalid_count = int(data.get("invalid_code_count", 0)) + 1
            if invalid_count >= MAX_INVALID_CODE_RETRIES:
                logger.warning(f"user_id={user_id}: kod {invalid_count} marta ketma-ket noto'g'ri kiritildi")
                await message.answer(
                    "🚫 Kod bir necha marta ketma-ket noto'g'ri kiritildi. "
                    "/start bilan qaytadan boshlang."
                )
                await _discard_client(user_id)
                await state.clear()
                return
            await state.update_data(invalid_code_count=invalid_count)
            await message.answer(
                f"❌ Kod noto'g'ri ({invalid_count}/{MAX_INVALID_CODE_RETRIES}). Qaytadan kiriting:"
            )
            return
        except PhoneCodeExpiredError:
            retries = int(data.get("code_expired_count", 0))
            if retries >= MAX_CODE_EXPIRED_RETRIES:
                logger.warning(f"user_id={user_id}: kod {retries + 1} marta ketma-ket muddati tugadi")
                await message.answer(
                    "🚫 Kod ketma-ket bir necha marta muddati tugab qoldi. Bu odatda ushbu telefon "
                    "raqami Telegram tomonidan cheklangan yoki bloklanganidan darak beradi.\n\n"
                    "Iltimos, <b>boshqa telefon raqami</b> bilan /start orqali qaytadan urinib ko'ring.",
                    parse_mode="HTML",
                )
                await _discard_client(user_id)
                await state.clear()
                return

            try:
                if not client.is_connected():
                    await client.connect()
                sent = await client.send_code_request(data["phone"])
            except FloodWaitError as e:
                minutes = max(1, e.seconds // 60)
                logger.warning(f"user_id={user_id}: FloodWait {e.seconds}s kod qayta so'rashda")
                await message.answer(
                    f"⏳ Telegram tomonidan vaqtinchalik cheklov qo'yildi (juda ko'p urinish tufayli). "
                    f"Iltimos ~{minutes} daqiqadan so'ng /start bilan qaytadan urinib ko'ring."
                )
                await _discard_client(user_id)
                await state.clear()
                return
            except Exception:  # noqa: BLE001
                logger.exception(f"user_id={user_id}: kodni qayta yuborishda xatolik")
                await message.answer("❌ Kod muddati tugadi va uni qayta yuborib bo'lmadi. /start bilan qaytadan boshlang.")
                await _discard_client(user_id)
                await state.clear()
                return

            await state.update_data(phone_code_hash=sent.phone_code_hash, code_expired_count=retries + 1)
            await message.answer("⏳ Kod muddati tugagan edi — yangi kod yuborildi. Iltimos, yangi kodni kiriting:")
            return
        except FloodWaitError as e:
            minutes = max(1, e.seconds // 60)
            logger.warning(f"user_id={user_id}: FloodWait {e.seconds}s sign_in'da")
            await message.answer(
                f"⏳ Telegram tomonidan vaqtinchalik cheklov qo'yildi. Iltimos ~{minutes} daqiqadan so'ng "
                "/start bilan qaytadan urinib ko'ring."
            )
            await _discard_client(user_id)
            await state.clear()
            return
        except Exception as exc:  # noqa: BLE001
            logger.exception(f"user_id={user_id}: sign_in'da kutilmagan xatolik: {type(exc).__name__}")
            await message.answer(
                "❌ Kutilmagan xatolik yuz berdi. Iltimos /start bilan qaytadan urinib ko'ring."
            )
            await _discard_client(user_id)
            await state.clear()
            return

        if not await client.is_user_authorized():
            await message.answer(
                "🔐 Sizda 2 bosqichli tasdiqlash (2FA) yoqilgan. Parolni kiriting:"
            )
            await state.set_state(RegistrationStates.waiting_2fa_password)
            return

        await _finish_registration(message, state, client)


@router.message(RegistrationStates.waiting_2fa_password)
async def process_2fa_password(message: Message, state: FSMContext):
    user_id = message.from_user.id
    async with _get_lock(user_id):
        password = (message.text or "").strip()
        await _safe_delete(message)

        client = _pending_clients.get(user_id)
        if client is None:
            await message.answer("⚠️ Sessiya muddati tugadi. /start bilan qaytadan boshlang.")
            await state.clear()
            return

        try:
            await client.sign_in(password=password)
        except PasswordHashInvalidError:
            # Haqiqatan ham parol noto'g'ri bo'lgan holat
            await message.answer("❌ Parol noto'g'ri. Qaytadan kiriting:")
            return
        except FloodWaitError as e:
            # Telegram tomonidan vaqtinchalik cheklov (juda ko'p urinish)
            minutes = max(1, e.seconds // 60)
            logger.warning(f"user_id={user_id}: 2FA da FloodWait {e.seconds}s")
            await message.answer(f"⏳ Juda ko'p urinish bo'ldi. Iltimos, ~{minutes} daqiqadan so'ng /start orqali qaytadan urinib ko'ring.")
            await _discard_client(user_id)
            await state.clear()
            return
        except Exception as exc:
            # Boshqa har qanday kutilmagan xatolik (logga yozamiz)
            logger.exception(f"user_id={user_id}: 2FA parolni tekshirishda xatolik: {type(exc).__name__}")
            await message.answer("❌ Kutilmagan texnik xatolik yuz berdi. Iltimos, /start bilan qaytadan boshlang.")
            await _discard_client(user_id)
            await state.clear()
            return
        finally:
            del password

        # Agar hech qanday xatolik chiqmasa, jarayonni yakunlashga o'tamiz
        await _finish_registration(message, state, client)


async def _finish_registration(message: Message, state: FSMContext, client) -> None:
    user_id = message.from_user.id

    if not await client.is_user_authorized():
        await message.answer(
            "❌ Avtorizatsiya yakunlanmadi (sessiya tasdiqlanmadi). /start bilan qaytadan urinib ko'ring."
        )
        await _discard_client(user_id)
        await state.clear()
        return

    data = await state.get_data()
    session_string = client.session.save()

    # Har bir foydalanuvchining SHAXSIY api_id/api_hash'i saqlanadi (global
    # app_settings.BOT_API_ID/BOT_API_HASH EMAS — ular botning lokal Bot API
    # server konfiguratsiyasiga tegishli, foydalanuvchi login'lariga aloqasi
    # yo'q). Buni aralashtirib yuborish barcha foydalanuvchilarni bitta
    # umumiy api_id ostida login qildirib, Telegram'ning anti-abuse tizimini
    # keraksiz ishga tushirar edi (tez-tez "kod muddati tugadi" xatoligi).
    await crud.save_user_credentials(
        user_id=user_id,
        api_id=data["api_id"],
        api_hash=data["api_hash"],
        phone=data["phone"],
        session_string=session_string,
    )

    # session_string allaqachon saqlandi — bu vaqtinchalik login client'ga
    # endi ehtiyoj yo'q, boshqa joylarda get_user_client orqali yangi client
    # yaratiladi. Shu sababli ulanishni yopamiz (resource leak'ning oldini olish).
    await _discard_client(user_id)
    await state.clear()

    await crud.log_activity(user_id, "user_registered")
    logger.info(f"user_id={user_id}: ro'yxatdan muvaffaqiyatli o'tdi")
    await message.answer(
        "🎉 Ro'yxatdan muvaffaqiyatli o'tdingiz! Endi vazifa yaratishingiz mumkin.",
        reply_markup=main_menu_kb(),
    )


@router.message(Command("cancel"))
async def cancel_registration(message: Message, state: FSMContext):
    user_id = message.from_user.id
    async with _get_lock(user_id):
        await _discard_client(user_id)
        await state.clear()
        await message.answer("❌ Bekor qilindi.")