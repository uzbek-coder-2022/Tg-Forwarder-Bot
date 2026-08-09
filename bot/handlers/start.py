"""/start, guruh a'zoligini tekshirish, bot guruhga qo'shilganda admin tekshiruvi (6A-bo'lim)."""
from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.filters import ChatMemberUpdatedFilter, Command, JOIN_TRANSITION
from aiogram.types import ChatMemberUpdated, Message

from bot.db import crud
from bot.keyboards.inline import main_menu_kb
from bot.keyboards.reply import main_reply_kb
from bot.services import alert_service
from bot.states.registration_states import RegistrationStates
from bot.utils.commands import set_admin_commands

router = Router(name="start")

ADMIN_REQUIRED_WARNING_TEXT = (
    "⚠️ Botni to'g'ri ishlashi uchun meni ushbu guruhda <b>admin</b> qiling "
    "(xabar yuborish/pin qilish huquqi bilan). Aks holda ba'zi funksiyalar "
    "(masalan maqsad kanalga xabar yuborish) ishlamasligi mumkin."
)


from aiogram.types import ReplyKeyboardRemove
from aiogram.filters import Command
# ... boshqa importlar (crud, RegistrationStates, set_admin_commands, vhk.) ...

@router.message(Command("start"))
async def cmd_start(message: Message, state):
    user = await crud.get_or_create_user(message.from_user.id, message.from_user.username, message.from_user.full_name)

    if await crud.is_admin(message.from_user.id):
        # Admin birinchi marta /start bosayotgan bo'lishi mumkin — startup sinxronizatsiyasi
        # o'sha paytda hali chat mavjud bo'lmagani sabab ishlamagan bo'lishi mumkin edi.
        try:
            await set_admin_commands(message.bot, message.from_user.id)
        except Exception:  # noqa: BLE001
            pass

    if not user.is_registered:
        await message.answer(
            "👋 Xush kelibsiz!\n\n"
            "Sizni ro'yxatdan o'tkazishimiz uchun Telegram telefon raqamingiz kerak bo'ladi.\n\n"
            "📱 Iltimos, telefon raqamingizni yuboring (masalan, +998901234567):",
            parse_mode="HTML",
            reply_markup=ReplyKeyboardRemove()  # Eski reply tugmalarni o'chirib tashlaydi
        )
        await state.set_state(RegistrationStates.waiting_phone)
        return

    await message.answer(
        "🏠 Asosiy menyu — nima qilishni xohlaysiz?",
        reply_markup=main_menu_kb(),
    )
    await message.answer("Yordamchi menyu:", reply_markup=main_reply_kb())
@router.my_chat_member(ChatMemberUpdatedFilter(member_status_changed=JOIN_TRANSITION))
async def on_bot_added_to_chat(event: ChatMemberUpdated, bot: Bot):
    """Bot guruh/kanalga qo'shilganda — admin huquqini tekshiradi (6A-bo'lim)."""
    member = await bot.get_chat_member(event.chat.id, bot.id)
    is_admin = member.status == "administrator"

    is_new_group = await crud.upsert_group(
        group_id=event.chat.id,
        title=event.chat.title,
        bot_is_admin=is_admin,
        added_by=event.from_user.id if event.from_user else None,
    )

    if not is_admin:
        await bot.send_message(event.chat.id, ADMIN_REQUIRED_WARNING_TEXT, parse_mode="HTML")

    if is_new_group:
        # Yangi guruh hali FAOLLASHTIRILMAGAN — a'zolari botdan foydalana olmaydi,
        # shu sabab super admin/adminlarga darhol xabar beriladi.
        await alert_service.notify(
            bot,
            event_type=f"new_group_{event.chat.id}",
            text=(
                f"🆕 Bot yangi guruhga qo'shildi: \"{event.chat.title}\" (ID: {event.chat.id}).\n"
                "Bu guruh hali FAOLLASHTIRILMAGAN — a'zolari botdan foydalana olmaydi. "
                "Faollashtirish uchun: /admin → 🏠 Guruhlar."
            ),
            severity="warning",
        )


@router.my_chat_member(F.new_chat_member.status.in_({"left", "kicked", "member"}))
async def on_bot_status_changed(event: ChatMemberUpdated, bot: Bot):
    """Bot admin huquqini yo'qotsa yoki guruhdan chiqarilsa — holatni yangilaydi."""
    if event.new_chat_member.status in ("left", "kicked"):
        await crud.upsert_group(event.chat.id, event.chat.title, bot_is_admin=False)
        return

    if event.new_chat_member.status == "member":
        # Bot admin bo'lmagan oddiy a'zoga aylantirilgan bo'lishi mumkin
        member = await bot.get_chat_member(event.chat.id, bot.id)
        is_admin = member.status == "administrator"
        await crud.upsert_group(event.chat.id, event.chat.title, bot_is_admin=is_admin)
        if not is_admin:
            await bot.send_message(event.chat.id, ADMIN_REQUIRED_WARNING_TEXT, parse_mode="HTML")