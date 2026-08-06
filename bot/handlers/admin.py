"""
Admin panel (4-bo'lim, 10.2-bo'lim).

Bitta xabar (panel) orqali ishlaydi — har bosilgan tugma yangi xabar
yubormaydi, aksincha O'SHA XABARNI TAHRIRLAYDI (`edit_text`). Faqat
foydalanuvchi matn kiritishi kerak bo'lgan joylarda (masalan yangi
admin ID'si) alohida so'rov ko'rinadi, lekin natija baribir asosiy
panel xabariga qaytariladi.
"""
from __future__ import annotations

import html

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from arq import create_pool
from arq.connections import RedisSettings
from sqlalchemy import func, select

from bot.config import settings
from bot.db import crud
from bot.db.database import get_session
from bot.db.models import AdminRole, AllowedGroup, ForwardTask, TaskStatus, User, UserCredentials
from bot.keyboards.inline import (
    admin_panel_kb,
    back_only_kb,
    blocked_chats_list_kb,
    blocked_chats_menu_kb,
    confirm_cancel_kb,
    groups_list_kb,
    with_back,
)
from bot.utils.commands import set_admin_commands

router = Router(name="admin")

PANEL_HOME_TEXT = "🛠 <b>Admin panel</b>"


class AdminStates(StatesGroup):
    waiting_new_admin_id = State()
    waiting_ban_user_id = State()
    waiting_setting_value = State()
    waiting_blocked_chat_id = State()
    waiting_blocked_chat_reason = State()


async def _require_admin(message_or_callback) -> bool:
    user_id = message_or_callback.from_user.id
    return await crud.is_admin(user_id)


async def _safe_edit(message, text: str, reply_markup=None, parse_mode: str | None = "HTML") -> None:
    """
    `edit_text` — agar matn/klaviatura avvalgisi bilan aynan bir xil bo'lsa,
    Telegram "message is not modified" xatosini qaytaradi — buni jim yutamiz,
    aks holda xatolikni qayta ko'taramiz.
    """
    try:
        await message.edit_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc):
            raise


async def _remember_panel(state: FSMContext, message: Message) -> None:
    """Matn kiritish kutilayotgan bosqichda — asosiy panel xabarining o'rnini eslab qolamiz."""
    await state.update_data(panel_chat_id=message.chat.id, panel_message_id=message.message_id)


async def _edit_remembered_panel(bot, state: FSMContext, text: str, reply_markup=None) -> bool:
    """Eslab qolingan panel xabarini tahrirlaydi. Muvaffaqiyatli bo'lsa True qaytaradi."""
    data = await state.get_data()
    chat_id = data.get("panel_chat_id")
    message_id = data.get("panel_message_id")
    if chat_id is None or message_id is None:
        return False
    try:
        await bot.edit_message_text(text, chat_id=chat_id, message_id=message_id, reply_markup=reply_markup, parse_mode="HTML")
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc):
            return False
    return True


@router.message(Command("admin"))
async def open_admin_panel(message: Message):
    if not await _require_admin(message):
        return  # jim o'tkazib yuborish — admin bo'lmagan foydalanuvchiga hech narsa bildirmaymiz
    await message.answer(PANEL_HOME_TEXT, reply_markup=admin_panel_kb(), parse_mode="HTML")


@router.callback_query(F.data == "admin:home")
async def go_home(callback: CallbackQuery, state: FSMContext):
    await state.clear()  # panel orqaga qaytganda har qanday oraliq kiritish holati bekor qilinadi
    await _safe_edit(callback.message, PANEL_HOME_TEXT, reply_markup=admin_panel_kb())
    await callback.answer()


# ---------- 👥 Adminlar ----------

@router.callback_query(F.data == "admin:admins")
async def show_admins_menu(callback: CallbackQuery, state: FSMContext):
    if not await _require_admin(callback):
        return await callback.answer()
    await _remember_panel(state, callback.message)
    await _safe_edit(
        callback.message,
        "👥 <b>Adminlar bo'limi</b>\n\nYangi admin qo'shish uchun uning user_id sini yuboring:",
        reply_markup=back_only_kb(),
    )
    await state.set_state(AdminStates.waiting_new_admin_id)
    await callback.answer()


@router.message(AdminStates.waiting_new_admin_id)
async def process_new_admin_id(message: Message, state: FSMContext):
    if not message.text or not message.text.isdigit():
        await message.answer("⚠️ Raqamli user_id kiriting:")
        return
    new_admin_id = int(message.text)
    await crud.add_admin(new_admin_id, added_by=message.from_user.id, role=AdminRole.ADMIN)
    await crud.log_activity(message.from_user.id, "admin_added", f"new_admin={new_admin_id}")

    try:
        await set_admin_commands(message.bot, new_admin_id)
    except Exception:  # noqa: BLE001 — yangi admin hali botga /start bosmagan bo'lishi mumkin
        pass

    await message.delete()  # foydalanuvchi yuborgan ID xabarini tozalaymiz, chat kamroq iflos bo'lsin
    edited = await _edit_remembered_panel(
        message.bot,
        state,
        f"✅ {new_admin_id} endi admin. U ham guruhlar/sozlamalarni boshqara oladi "
        "(lekin admin qo'sha olmaydi — bu faqat super_admin huquqi).\n\n" + PANEL_HOME_TEXT,
        reply_markup=admin_panel_kb(),
    )
    if not edited:
        await message.answer(
            f"✅ {new_admin_id} endi admin.", reply_markup=back_only_kb()
        )
    await state.clear()


# ---------- 🏠 Guruhlar ----------

async def _render_groups_list(message, edit: bool = True) -> None:
    groups = await crud.list_all_groups()  # barcha guruhlar — faol va kutilmoqdagilar ham

    if not groups:
        text = "Hozircha botga qo'shilgan guruhlar yo'q."
        markup = back_only_kb()
    else:
        triples = [(g.group_id, g.title or str(g.group_id), g.is_active) for g in groups]
        lines = []
        for g in groups:
            bot_status = "✅ Admin" if g.bot_is_admin else "⚠️ Bot admin emas"
            access_status = "🟢 Faol (a'zolar botdan foydalana oladi)" if g.is_active else "🟡 Kutilmoqda (hali faollashtirilmagan)"
            lines.append(f"• {html.escape(g.title or str(g.group_id))}\n   {bot_status} | {access_status}")
        text = (
            "🏠 <b>Guruhlar</b>\n\n" + "\n".join(lines) +
            "\n\n⚠️ Faqat 🟢 Faol guruh a'zolari botdan foydalana oladi. Yangi guruhlar avtomatik faollashtirilmaydi."
        )
        markup = with_back(groups_list_kb(triples))

    if edit:
        await _safe_edit(message, text, reply_markup=markup)
    else:
        await message.answer(text, reply_markup=markup, parse_mode="HTML")


@router.callback_query(F.data == "admin:groups")
async def show_groups(callback: CallbackQuery):
    if not await _require_admin(callback):
        return await callback.answer()
    await _render_groups_list(callback.message)
    await callback.answer()


@router.callback_query(F.data.startswith("admin:groups:toggle:"))
async def toggle_group_active(callback: CallbackQuery):
    if not await _require_admin(callback):
        return await callback.answer()
    group_id = int(callback.data.split(":")[-1])

    groups = await crud.list_all_groups()
    group = next((g for g in groups if g.group_id == group_id), None)
    if group is None:
        await callback.answer("⚠️ Bu guruh topilmadi.", show_alert=True)
        return

    new_state = not group.is_active
    await crud.set_group_active(group_id, new_state)
    await crud.log_activity(
        callback.from_user.id, "group_activated" if new_state else "group_deactivated", f"group_id={group_id}"
    )

    await _render_groups_list(callback.message)  # ro'yxatni yangilangan holat bilan qayta chizamiz
    await callback.answer("✅ Faollashtirildi" if new_state else "⛔ Faolsizlantirildi")


@router.callback_query(F.data.startswith("admin:groups:remove:"))
async def remove_group(callback: CallbackQuery):
    if not await _require_admin(callback):
        return await callback.answer()
    group_id = int(callback.data.split(":")[-1])
    removed = await crud.remove_group(group_id)
    if removed:
        await crud.log_activity(callback.from_user.id, "group_removed", f"group_id={group_id}")
        await callback.answer("✅ Guruh o'chirildi")
    else:
        await callback.answer("⚠️ Bu guruh topilmadi (allaqachon o'chirilgan bo'lishi mumkin)", show_alert=True)
    await _render_groups_list(callback.message)


# ---------- 🚫 Taqiqlangan kanal va guruhlar ----------
# (masalan admin o'zining shaxsiy kanalini bot orqali ko'chirilishidan himoya qilish uchun)

@router.callback_query(F.data == "admin:blocked")
async def show_blocked_chats_menu(callback: CallbackQuery):
    if not await _require_admin(callback):
        return await callback.answer()
    await _safe_edit(
        callback.message,
        "🚫 <b>Taqiqlangan kanal/guruhlar</b>\n\n"
        "Bu ro'yxatga qo'shilgan kanal/guruhdan yoki unga hech kim (hatto a'zo bo'lsa ham) "
        "ko'chirish qila olmaydi.",
        reply_markup=with_back(blocked_chats_menu_kb()),
    )
    await callback.answer()


@router.callback_query(F.data == "admin:blocked:add")
async def start_add_blocked_chat(callback: CallbackQuery, state: FSMContext):
    if not await _require_admin(callback):
        return await callback.answer()
    await _remember_panel(state, callback.message)
    await _safe_edit(
        callback.message,
        "Taqiqlanadigan kanal/guruh ID sini yuboring (masalan -1001234567890):",
        reply_markup=back_only_kb(),
    )
    await state.set_state(AdminStates.waiting_blocked_chat_id)
    await callback.answer()


@router.message(AdminStates.waiting_blocked_chat_id)
async def process_blocked_chat_id(message: Message, state: FSMContext):
    text = (message.text or "").strip()
    if not text.lstrip("-").isdigit():
        await message.answer("⚠️ ID faqat raqamlardan iborat bo'lishi kerak (masalan -1001234567890). Qaytadan yuboring:")
        return
    await state.update_data(blocked_chat_id=int(text))
    await message.delete()
    await _edit_remembered_panel(
        message.bot, state,
        "Sababini yozing (ixtiyoriy, o'tkazib yuborish uchun \"-\" yuboring):",
        reply_markup=back_only_kb(),
    )
    await state.set_state(AdminStates.waiting_blocked_chat_reason)


@router.message(AdminStates.waiting_blocked_chat_reason)
async def process_blocked_chat_reason(message: Message, state: FSMContext):
    reason = None if (message.text or "").strip() == "-" else (message.text or "").strip()
    data = await state.get_data()
    chat_id = data["blocked_chat_id"]

    await crud.add_blocked_chat(chat_id=chat_id, title=None, reason=reason, added_by=message.from_user.id)
    await crud.log_activity(message.from_user.id, "chat_blocked", f"chat_id={chat_id} reason={reason}")
    await message.delete()

    edited = await _edit_remembered_panel(
        message.bot, state,
        f"✅ Kanal/guruh {chat_id} taqiqlangan kanallar ro'yxatiga qo'shildi.\n\n" + PANEL_HOME_TEXT,
        reply_markup=admin_panel_kb(),
    )
    if not edited:
        await message.answer(f"✅ Kanal/guruh {chat_id} taqiqlangan ro'yxatga qo'shildi.", reply_markup=back_only_kb())
    await state.clear()


async def _render_blocked_list(message) -> None:
    chats = await crud.list_blocked_chats()
    if not chats:
        await _safe_edit(message, "Hozircha taqiqlangan kanallar yo'q.", reply_markup=back_only_kb())
        return

    pairs = [(c.chat_id, c.title or str(c.chat_id)) for c in chats]
    lines = [f"• {html.escape(c.title or str(c.chat_id))}" + (f" — {html.escape(c.reason)}" if c.reason else "") for c in chats]
    await _safe_edit(
        message,
        "🚫 <b>Taqiqlangan kanal/guruhlar</b> (o'chirish uchun bosing):\n" + "\n".join(lines),
        reply_markup=with_back(blocked_chats_list_kb(pairs)),
    )


@router.callback_query(F.data == "admin:blocked:list")
async def show_blocked_chats_list(callback: CallbackQuery):
    if not await _require_admin(callback):
        return await callback.answer()
    await _render_blocked_list(callback.message)
    await callback.answer()


@router.callback_query(F.data.startswith("admin:blocked:remove:"))
async def remove_blocked_chat(callback: CallbackQuery):
    if not await _require_admin(callback):
        return await callback.answer()
    chat_id = int(callback.data.split(":")[-1])
    removed = await crud.remove_blocked_chat(chat_id)
    if removed:
        await crud.log_activity(callback.from_user.id, "chat_unblocked", f"chat_id={chat_id}")
        await callback.answer("✅ Ro'yxatdan olib tashlandi")
    else:
        await callback.answer("⚠️ Bu kanal topilmadi (allaqachon o'chirilgan bo'lishi mumkin)", show_alert=True)
    await _render_blocked_list(callback.message)


# ---------- ⚙️ Sozlamalar ----------

_EDITABLE_SETTINGS = [
    ("default_max_messages_per_task", str(settings.DEFAULT_MAX_MESSAGES_PER_TASK)),
    ("max_concurrent_tasks_per_user", str(settings.MAX_CONCURRENT_TASKS_PER_USER)),
    ("delay_between_messages_sec", str(settings.DELAY_BETWEEN_MESSAGES_SEC)),
    ("max_tasks_per_day", str(settings.MAX_TASKS_PER_DAY)),
]


@router.callback_query(F.data == "admin:settings")
async def show_settings(callback: CallbackQuery):
    if not await _require_admin(callback):
        return await callback.answer()

    lines = []
    for key, default in _EDITABLE_SETTINGS:
        value = await crud.get_setting(key, default)
        lines.append(f"• <code>{key}</code> = {html.escape(str(value))}")
    lines.append("\nO'zgartirish uchun: <code>/setconfig KEY QIYMAT</code>")
    await _safe_edit(callback.message, "⚙️ <b>Sozlamalar</b>:\n" + "\n".join(lines), reply_markup=back_only_kb())
    await callback.answer()


@router.message(Command("setconfig"))
async def set_config_value(message: Message):
    if not await _require_admin(message):
        return
    parts = (message.text or "").split(maxsplit=2)
    if len(parts) != 3:
        await message.answer("Foydalanish: /setconfig KEY QIYMAT")
        return
    _, key, value = parts
    valid_keys = {k for k, _ in _EDITABLE_SETTINGS}
    if key not in valid_keys:
        await message.answer(f"⚠️ Noma'lum kalit. Ruxsat etilganlar: {', '.join(valid_keys)}")
        return
    await crud.set_setting(key, value)
    await crud.log_activity(message.from_user.id, "config_changed", f"{key}={value}")
    # /setconfig alohida buyruq sifatida istalgan vaqtda yuborilishi mumkin (panel navigatsiyasidan
    # tashqarida), shu sabab bu yerda yangi xabar bilan javob beramiz, lekin panelga qaytish tugmasi bilan.
    await message.answer(f"✅ Yangilandi: {key} = {value}", reply_markup=back_only_kb())


# ---------- 🚫 Bloklash ----------

@router.callback_query(F.data == "admin:ban")
async def start_ban_flow(callback: CallbackQuery, state: FSMContext):
    if not await _require_admin(callback):
        return await callback.answer()
    await _remember_panel(state, callback.message)
    await _safe_edit(callback.message, "Bloklanadigan user_id ni yuboring:", reply_markup=back_only_kb())
    await state.set_state(AdminStates.waiting_ban_user_id)
    await callback.answer()


@router.message(AdminStates.waiting_ban_user_id)
async def process_ban_user_id(message: Message, state: FSMContext):
    if not message.text or not message.text.isdigit():
        await message.answer("⚠️ Raqamli user_id kiriting:")
        return
    target_id = int(message.text)
    await state.update_data(ban_target=target_id)
    await message.delete()

    edited = await _edit_remembered_panel(
        message.bot, state,
        f"⚠️ {target_id} ni bloklashni tasdiqlaysizmi?",
        reply_markup=confirm_cancel_kb(f"admin:ban:confirm:{target_id}", cancel_data="admin:home"),
    )
    if not edited:
        await message.answer(
            f"⚠️ {target_id} ni bloklashni tasdiqlaysizmi?",
            reply_markup=confirm_cancel_kb(f"admin:ban:confirm:{target_id}", cancel_data="admin:home"),
        )
    # state waiting_ban_user_id'dan chiqamiz, lekin panel o'rni saqlanib qoladi (confirm bosqichi uchun kerak emas)
    await state.set_state(None)


@router.callback_query(F.data.startswith("admin:ban:confirm:"))
async def confirm_ban(callback: CallbackQuery, state: FSMContext):
    if not await _require_admin(callback):
        return await callback.answer()
    target_id = int(callback.data.split(":")[-1])
    await crud.set_user_banned(target_id, True)
    await crud.log_activity(callback.from_user.id, "user_banned", f"target={target_id}")
    await state.clear()
    await _safe_edit(
        callback.message,
        f"🚫 Foydalanuvchi {target_id} bloklandi. Endi bot bilan ishlay olmaydi.\n\n" + PANEL_HOME_TEXT,
        reply_markup=admin_panel_kb(),
    )
    await callback.answer()


# ---------- 📊 Statistika ----------

@router.callback_query(F.data == "admin:stats")
async def show_stats(callback: CallbackQuery):
    if not await _require_admin(callback):
        return await callback.answer()

    async with get_session() as session:
        total_users = (await session.execute(select(func.count()).select_from(User))).scalar_one()
        registered = (
            await session.execute(select(func.count()).select_from(User).where(User.is_registered == True))  # noqa: E712
        ).scalar_one()
        active_tasks = (
            await session.execute(
                select(func.count()).select_from(ForwardTask).where(ForwardTask.status == TaskStatus.RUNNING)
            )
        ).scalar_one()
        invalid_sessions = (
            await session.execute(
                select(func.count()).select_from(UserCredentials).where(UserCredentials.is_session_valid == False)  # noqa: E712
            )
        ).scalar_one()
        groups_not_admin = (
            await session.execute(
                select(func.count()).select_from(AllowedGroup).where(AllowedGroup.bot_is_admin == False)  # noqa: E712
            )
        ).scalar_one()

    text = (
        "📊 <b>Statistika</b>:\n"
        f"👥 Jami foydalanuvchilar: {total_users}\n"
        f"✅ Ro'yxatdan o'tgan: {registered}\n"
        f"🚀 Faol tasklar: {active_tasks}\n"
        f"🔐 Sessiyasi yaroqsiz: {invalid_sessions}\n"
        f"⚠️ Admin bo'lmagan guruhlar: {groups_not_admin}"
    )
    await _safe_edit(callback.message, text, reply_markup=back_only_kb())
    await callback.answer()


# ---------- 📡 Navbat holati (6B.6-bo'lim) ----------

@router.callback_query(F.data == "admin:queue")
async def show_queue_status(callback: CallbackQuery):
    if not await _require_admin(callback):
        return await callback.answer()

    pool = await create_pool(RedisSettings.from_dsn(settings.REDIS_URL))
    try:
        queued = await pool.queued_jobs()
        text = f"📡 <b>Navbat holati</b>:\nKutayotgan job'lar: {len(queued)}"
    finally:
        await pool.close()

    await _safe_edit(callback.message, text, reply_markup=back_only_kb())
    await callback.answer()


# ---------- 📜 Faoliyat jurnali ("kim nima qilayotganini kuzatish") ----------

@router.callback_query(F.data == "admin:activity")
async def show_activity_log(callback: CallbackQuery):
    if not await _require_admin(callback):
        return await callback.answer()

    entries = await crud.get_recent_activity(limit=20)
    if not entries:
        await _safe_edit(callback.message, "Hozircha faoliyat yozuvlari yo'q.", reply_markup=back_only_kb())
        await callback.answer()
        return

    lines = []
    for e in entries:
        ts = e.created_at.strftime("%d.%m %H:%M") if e.created_at else "?"
        line = f"• {ts} — user {e.user_id} — {html.escape(e.action)}"
        if e.details:
            line += f" ({html.escape(e.details)})"
        lines.append(line)

    await _safe_edit(
        callback.message,
        "📜 <b>So'nggi faoliyat</b> (oxirgi 20 ta):\n" + "\n".join(lines),
        reply_markup=back_only_kb(),
    )
    await callback.answer()