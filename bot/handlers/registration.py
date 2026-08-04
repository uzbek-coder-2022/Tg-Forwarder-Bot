"""
Ro'yxatdan o'tish FSM oqimi (3.2-bo'lim).

Xavfsizlik qoidasi: har bir maxfiy xabar (api_hash, telefon, kod, 2FA parol)
bot tomonidan o'qib olingach DARHOL o'chiriladi. 2FA parol esa bazaga umuman
yozilmaydi — faqat shu handler ichida, RAM'da bir martalik ishlatiladi.
"""
from __future__ import annotations

from aiogram import Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from loguru import logger
from telethon.errors import (
    FloodWaitError,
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


async def _safe_delete(message: Message) -> None:
    """Maxfiy xabarni chatdan o'chirishga urinadi — xatolik bo'lsa jim o'tkazib yuboriladi."""
    try:
        await message.delete()
    except TelegramBadRequest:
        pass


@router.message(RegistrationStates.waiting_api_id)
async def process_api_id(message: Message, state: FSMContext):
    if not message.text or not message.text.isdigit():
        await message.answer("⚠️ API ID faqat raqamlardan iborat bo'lishi kerak. Qaytadan yuboring:")
        return
    await state.update_data(api_id=int(message.text))
    await _safe_delete(message)
    await message.answer("✅ Qabul qilindi. Endi <b>API HASH</b> ni yuboring:", parse_mode="HTML")
    await state.set_state(RegistrationStates.waiting_api_hash)


@router.message(RegistrationStates.waiting_api_hash)
async def process_api_hash(message: Message, state: FSMContext):
    api_hash = (message.text or "").strip()
    if len(api_hash) < 10:
        await message.answer("⚠️ API HASH noto'g'ri ko'rinishda. Qaytadan yuboring:")
        return
    await state.update_data(api_hash=api_hash)
    await _safe_delete(message)
    await message.answer(
        "✅ Qabul qilindi (xabaringiz xavfsizlik uchun o'chirildi).\n\n"
        "📱 Telefon raqamingizni yuboring (masalan +998901234567):"
    )
    await state.set_state(RegistrationStates.waiting_phone)


@router.message(RegistrationStates.waiting_phone)
async def process_phone(message: Message, state: FSMContext):
    phone = (message.text or "").strip()
    if not phone.startswith("+") or not phone[1:].isdigit():
        await message.answer("⚠️ Telefon raqami +XXXXXXXXXXX formatida bo'lishi kerak. Qaytadan yuboring:")
        return

    data = await state.get_data()
    await _safe_delete(message)

    try:
        client = await telethon_service.create_client_for_login(data["api_id"], data["api_hash"])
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

    await state.update_data(phone=phone, phone_code_hash=sent.phone_code_hash)
    # Client obyektini FSM storage'ga saqlab bo'lmaydi — vaqtinchalik xotirada state ichida ID orqali saqlaymiz
    _pending_clients[message.from_user.id] = client

    await message.answer("📩 Tasdiqlash kodi yuborildi. Kodni kiriting:")
    await state.set_state(RegistrationStates.waiting_code)


# Login jarayonidagi vaqtinchalik client'lar (FSM storage serializable bo'lmagani uchun)
_pending_clients: dict[int, "telethon_service.TelegramClient"] = {}


MAX_CODE_EXPIRED_RETRIES = 2  # shu sonidan ko'p sikl bo'lib ketmasligi uchun (sikl-bug tuzatildi)


@router.message(RegistrationStates.waiting_code)
async def process_code(message: Message, state: FSMContext):
    code = (message.text or "").strip()
    await _safe_delete(message)

    data = await state.get_data()
    client = _pending_clients.get(message.from_user.id)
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
        await message.answer("❌ Kod noto'g'ri. Qaytadan kiriting:")
        return
    except PhoneCodeExpiredError:
        retries = int(data.get("code_expired_count", 0))
        if retries >= MAX_CODE_EXPIRED_RETRIES:
            # Sikl bo'lib ketmasligi uchun qattiq chegara — bu yerdan keyin
            # to'xtatib, foydalanuvchiga tushunarli tavsiya beramiz.
            logger.warning(f"user_id={message.from_user.id}: kod {retries + 1} marta ketma-ket muddati tugadi")
            await message.answer(
                "🚫 Kod ketma-ket bir necha marta muddati tugab qoldi. Bu odatda ushbu telefon "
                "raqami Telegram tomonidan cheklangan yoki bloklanganidan darak beradi.\n\n"
                "Iltimos, <b>boshqa telefon raqami</b> bilan /start orqali qaytadan urinib ko'ring.",
                parse_mode="HTML",
            )
            _pending_clients.pop(message.from_user.id, None)
            await state.clear()
            return

        # Kod muddati tugagan — yangi kod so'raymiz, foydalanuvchi qaytadan /start
        # dan boshlamasin uchun shu yerning o'zida tiklaymiz.
        try:
            if not client.is_connected():
                await client.connect()
            # 2-urinishdan boshlab SMS orqali yuborishga majburlaymiz — ilova ichidagi
            # kod (app-code) boshqa faol qurilmaga ketib, tez orada eskirib qolishi mumkin.
            sent = await client.send_code_request(data["phone"], force_sms=retries >= 1)
        except FloodWaitError as e:
            minutes = max(1, e.seconds // 60)
            logger.warning(f"user_id={message.from_user.id}: FloodWait {e.seconds}s kod qayta so'rashda")
            await message.answer(
                f"⏳ Telegram tomonidan vaqtinchalik cheklov qo'yildi (juda ko'p urinish tufayli). "
                f"Iltimos ~{minutes} daqiqadan so'ng /start bilan qaytadan urinib ko'ring."
            )
            _pending_clients.pop(message.from_user.id, None)
            await state.clear()
            return
        except Exception:  # noqa: BLE001
            logger.exception(f"user_id={message.from_user.id}: kodni qayta yuborishda xatolik")
            await message.answer("❌ Kod muddati tugadi va uni qayta yuborib bo'lmadi. /start bilan qaytadan boshlang.")
            _pending_clients.pop(message.from_user.id, None)
            await state.clear()
            return

        await state.update_data(phone_code_hash=sent.phone_code_hash, code_expired_count=retries + 1)
        await message.answer("⏳ Kod muddati tugagan edi — yangi kod yuborildi. Iltimos, yangi kodni kiriting:")
        return
    except FloodWaitError as e:
        minutes = max(1, e.seconds // 60)
        logger.warning(f"user_id={message.from_user.id}: FloodWait {e.seconds}s sign_in'da")
        await message.answer(
            f"⏳ Telegram tomonidan vaqtinchalik cheklov qo'yildi. Iltimos ~{minutes} daqiqadan so'ng "
            "/start bilan qaytadan urinib ko'ring."
        )
        _pending_clients.pop(message.from_user.id, None)
        await state.clear()
        return
    except Exception as exc:  # noqa: BLE001 — kutilmagan Telethon/RPC xatosi, siklga tushib qolmasligi uchun
        logger.exception(f"user_id={message.from_user.id}: sign_in'da kutilmagan xatolik: {type(exc).__name__}")
        await message.answer(
            "❌ Kutilmagan xatolik yuz berdi. Iltimos /start bilan qaytadan urinib ko'ring."
        )
        _pending_clients.pop(message.from_user.id, None)
        await state.clear()
        return

    # MUHIM XAVFSIZLIK TEKSHIRUVI: ba'zi chekka holatlarda (Telethon/Telegram tomonidagi
    # o'zgaruvchan xatti-harakat) sign_in() 2FA talab qilinishiga qaramay istisno
    # chiqarmasdan "muvaffaqiyatli" tugashi mumkin. Shu sababli bu yerda HAR DOIM
    # is_user_authorized() orqali haqiqatan tizimga kirilganini tasdiqlaymiz — aks holda
    # 2FA parolini so'raymiz. Bu holda 2FA so'ralmay yaroqsiz/yarim-avtorizatsiyalangan
    # sessiya bazaga yozilib qolishining oldini oladi.
    if not await client.is_user_authorized():
        await message.answer(
            "🔐 Sizda 2 bosqichli tasdiqlash (2FA) yoqilgan. Parolni kiriting:"
        )
        await state.set_state(RegistrationStates.waiting_2fa_password)
        return

    await _finish_registration(message, state, client)


@router.message(RegistrationStates.waiting_2fa_password)
async def process_2fa_password(message: Message, state: FSMContext):
    password = (message.text or "").strip()
    await _safe_delete(message)  # 2FA parol darhol chatdan o'chiriladi

    client = _pending_clients.get(message.from_user.id)
    if client is None:
        await message.answer("⚠️ Sessiya muddati tugadi. /start bilan qaytadan boshlang.")
        await state.clear()
        return

    try:
        await client.sign_in(password=password)
    except Exception:  # noqa: BLE001 — noto'g'ri parol va h.k.
        await message.answer("❌ Parol noto'g'ri. Qaytadan kiriting:")
        return
    finally:
        # 2FA parol — Python obyekti sifatida ham xotiradan chiqarib yuboramiz (8-taklif)
        del password

    await _finish_registration(message, state, client)


async def _finish_registration(message: Message, state: FSMContext, client) -> None:
    # Yakuniy himoya qatlami: har ikki yo'ldan (oddiy kod / 2FA) kelsa ham,
    # sessiya haqiqatan avtorizatsiyadan o'tganini oxirgi marta tasdiqlaymiz —
    # aks holda yaroqsiz sessiya bazaga yozilib, keyinchalik "session_revoked"
    # xatosi bilan chalkash natija berishining oldini olamiz.
    if not await client.is_user_authorized():
        await message.answer(
            "❌ Avtorizatsiya yakunlanmadi (sessiya tasdiqlanmadi). /start bilan qaytadan urinib ko'ring."
        )
        _pending_clients.pop(message.from_user.id, None)
        await state.clear()
        return

    data = await state.get_data()
    session_string = client.session.save()
    await crud.save_user_credentials(
        user_id=message.from_user.id,
        api_id=data["api_id"],
        api_hash=data["api_hash"],
        phone=data["phone"],
        session_string=session_string,
    )
    _pending_clients.pop(message.from_user.id, None)
    await state.clear()

    await crud.log_activity(message.from_user.id, "user_registered")
    logger.info(f"user_id={message.from_user.id}: ro'yxatdan muvaffaqiyatli o'tdi")
    await message.answer(
        "🎉 Ro'yxatdan muvaffaqiyatli o'tdingiz! Endi vazifa yaratishingiz mumkin.",
        reply_markup=main_menu_kb(),
    )


@router.message(Command("cancel"))
async def cancel_registration(message: Message, state: FSMContext):
    _pending_clients.pop(message.from_user.id, None)
    await state.clear()
    await message.answer("❌ Bekor qilindi.")