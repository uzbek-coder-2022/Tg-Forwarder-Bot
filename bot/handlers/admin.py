"""
Admin panel (4-bo'lim, 10.2-bo'lim).

Faqat `crud.is_admin()` True qaytargan foydalanuvchilar uchun ishlaydi.
Har bir amal tasdiqlash bosqichi bilan (inline tugmalar).
"""
from __future__ import annotations

from aiogram import F, Router
from aiogram.enums import ParseMode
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
from bot.keyboards.inline import admin_panel_kb, blocked_chats_list_kb, blocked_chats_menu_kb, confirm_cancel_kb, groups_list_kb
from bot.utils.commands import set_admin_commands

router = Router(name="admin")


class AdminStates(StatesGroup):
    waiting_new_admin_id = State()
    waiting_ban_user_id = State()
    waiting_setting_value = State()
    waiting_blocked_chat_id = State()
    waiting_blocked_chat_reason = State()


async def _require_admin(message_or_callback) -> bool:
    user_id = message_or_callback.from_user.id
    return await crud.is_admin(user_id)


@router.message(Command("admin"))
async def open_admin_panel(message: Message):
    if not await _require_admin(message):
        return  # jim o'tkazib yuborish — admin bo'lmagan foydalanuvchiga hech narsa bildirmaymiz
    await message.answer("🛠 Admin panel", reply_markup=admin_panel_kb())


# ---------- 👥 Adminlar ----------

@router.callback_query(F.data == "admin:admins")
async def show_admins_menu(callback: CallbackQuery):
    if not await _require_admin(callback):
        return await callback.answer()
    await callback.message.answer("👥 Adminlar bo'limi.\nYangi admin qo'shish uchun user_id yuboring:")
    await callback.answer()


@router.message(AdminStates.waiting_new_admin_id)
async def process_new_admin_id(message: Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("⚠️ Raqamli user_id kiriting:")
        return
    new_admin_id = int(message.text)
    await crud.add_admin(new_admin_id, added_by=message.from_user.id, role=AdminRole.ADMIN)
    await state.clear()

    try:
        await set_admin_commands(message.bot, new_admin_id)
    except Exception:  # noqa: BLE001 — yangi admin hali botga /start bosmagan bo'lishi mumkin
        pass

    await message.answer(
        f"✅ {new_admin_id} endi admin. U ham guruhlar/sozlamalarni boshqara oladi "
        "(lekin admin qo'sha olmaydi — bu faqat super_admin huquqi)."
    )


# ---------- 🏠 Guruhlar ----------

@router.callback_query(F.data == "admin:groups")
async def show_groups(callback: CallbackQuery):
    if not await _require_admin(callback):
        return await callback.answer()

    async with get_session() as session:
        result = await session.execute(select(AllowedGroup).where(AllowedGroup.is_active == True))  # noqa: E712
        groups = list(result.scalars().all())

    if not groups:
        await callback.message.answer("Hozircha ro'yxatga olingan guruhlar yo'q.")
        await callback.answer()
        return

    pairs = [(g.group_id, g.title or str(g.group_id)) for g in groups]
    lines = []
    for g in groups:
        status = "✅ Admin" if g.bot_is_admin else "⚠️ Admin emas"
        lines.append(f"• {g.title or g.group_id} — {status}")
    await callback.message.answer(
        "🏠 Guruhlar (o'chirish uchun bosing):\n" + "\n".join(lines),
        reply_markup=groups_list_kb(pairs),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("admin:groups:remove:"))
async def remove_group(callback: CallbackQuery):
    if not await _require_admin(callback):
        return await callback.answer()
    group_id = int(callback.data.split(":")[-1])
    removed = await crud.remove_group(group_id)
    if removed:
        await callback.message.answer(
            f"✅ Guruh {group_id} ruxsat etilganlar ro'yxatidan olib tashlandi. "
            "Endi shu guruh a'zolari botdan foydalana olmaydi."
        )
    else:
        await callback.message.answer("⚠️ Bu guruh ro'yxatda topilmadi (allaqachon o'chirilgan bo'lishi mumkin).")
    await callback.answer()


# ---------- 🚫 Taqiqlangan kanal va guruhlar ----------
# (masalan admin o'zining shaxsiy kanalini bot orqali ko'chirilishidan himoya qilish uchun)

@router.callback_query(F.data == "admin:blocked")
async def show_blocked_chats_menu(callback: CallbackQuery):
    if not await _require_admin(callback):
        return await callback.answer()
    await callback.message.answer(
        "🚫 Taqiqlangan kanallar/guruhlar.\n\n"
        "Bu ro'yxatga qo'shilgan kanal/guruhdan yoki unga hech kim (hatto a'zo bo'lsa ham) "
        "ko'chirish qila olmaydi.",
        reply_markup=blocked_chats_menu_kb(),
    )
    await callback.answer()


@router.callback_query(F.data == "admin:blocked:add")
async def start_add_blocked_chat(callback: CallbackQuery, state: FSMContext):
    if not await _require_admin(callback):
        return await callback.answer()
    await callback.message.answer(
        "Taqiqlanadigan kanal/guruh ID sini yuboring (masalan -1001234567890):"
    )
    await state.set_state(AdminStates.waiting_blocked_chat_id)
    await callback.answer()


@router.message(AdminStates.waiting_blocked_chat_id)
async def process_blocked_chat_id(message: Message, state: FSMContext):
    text = message.text.strip()
    if not text.lstrip("-").isdigit():
        await message.answer("⚠️ ID faqat raqamlardan iborat bo'lishi kerak (masalan -1001234567890). Qaytadan yuboring:")
        return
    await state.update_data(blocked_chat_id=int(text))
    await message.answer("Sababini yozing (ixtiyoriy, o'tkazib yuborish uchun \"-\" yuboring):")
    await state.set_state(AdminStates.waiting_blocked_chat_reason)


@router.message(AdminStates.waiting_blocked_chat_reason)
async def process_blocked_chat_reason(message: Message, state: FSMContext):
    reason = None if message.text.strip() == "-" else message.text.strip()
    data = await state.get_data()
    chat_id = data["blocked_chat_id"]

    await crud.add_blocked_chat(chat_id=chat_id, title=None, reason=reason, added_by=message.from_user.id)
    await state.clear()
    await message.answer(f"✅ Kanal/guruh {chat_id} taqiqlangan kanallar ro'yxatiga qo'shildi.")


@router.callback_query(F.data == "admin:blocked:list")
async def show_blocked_chats_list(callback: CallbackQuery):
    if not await _require_admin(callback):
        return await callback.answer()

    chats = await crud.list_blocked_chats()
    if not chats:
        await callback.message.answer("Hozircha taqiqlangan kanallar yo'q.")
        await callback.answer()
        return

    pairs = [(c.chat_id, c.title or str(c.chat_id)) for c in chats]
    lines = [f"• {c.title or c.chat_id}" + (f" — {c.reason}" if c.reason else "") for c in chats]
    await callback.message.answer(
        "🚫 Taqiqlangan kanal/guruhlar (o'chirish uchun bosing):\n" + "\n".join(lines),
        reply_markup=blocked_chats_list_kb(pairs),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("admin:blocked:remove:"))
async def remove_blocked_chat(callback: CallbackQuery):
    if not await _require_admin(callback):
        return await callback.answer()
    chat_id = int(callback.data.split(":")[-1])
    removed = await crud.remove_blocked_chat(chat_id)
    if removed:
        await callback.message.answer(f"✅ {chat_id} taqiqlangan kanallar ro'yxatidan olib tashlandi.")
    else:
        await callback.message.answer("⚠️ Bu kanal ro'yxatda topilmadi (allaqachon o'chirilgan bo'lishi mumkin).")
    await callback.answer()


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
        lines.append(f"• <code>{key}</code> = {value}")
    lines.append("\nO'zgartirish uchun: <code>/setconfig KEY QIYMAT</code>")
    await callback.message.answer("⚙️ Sozlamalar:\n" + "\n".join(lines), parse_mode=ParseMode.HTML)
    await callback.answer()


@router.message(Command("setconfig"))
async def set_config_value(message: Message):
    if not await _require_admin(message):
        return
    parts = message.text.split(maxsplit=2)
    if len(parts) != 3:
        await message.answer("Foydalanish: /setconfig KEY QIYMAT")
        return
    _, key, value = parts
    valid_keys = {k for k, _ in _EDITABLE_SETTINGS}
    if key not in valid_keys:
        await message.answer(f"⚠️ Noma'lum kalit. Ruxsat etilganlar: {', '.join(valid_keys)}")
        return
    await crud.set_setting(key, value)
    await message.answer(f"✅ Yangilandi: {key} = {value}")


# ---------- 🚫 Bloklash ----------

@router.callback_query(F.data == "admin:ban")
async def start_ban_flow(callback: CallbackQuery, state: FSMContext):
    if not await _require_admin(callback):
        return await callback.answer()
    await callback.message.answer("Bloklanadigan user_id ni yuboring:")
    await state.set_state(AdminStates.waiting_ban_user_id)
    await callback.answer()


@router.message(AdminStates.waiting_ban_user_id)
async def process_ban_user_id(message: Message, state: FSMContext):
    if not message.text.isdigit():
        await message.answer("⚠️ Raqamli user_id kiriting:")
        return
    target_id = int(message.text)
    await state.update_data(ban_target=target_id)
    await state.clear()
    await message.answer(
        f"⚠️ {target_id} ni bloklashni tasdiqlaysizmi?",
        reply_markup=confirm_cancel_kb(f"admin:ban:confirm:{target_id}"),
    )


@router.callback_query(F.data.startswith("admin:ban:confirm:"))
async def confirm_ban(callback: CallbackQuery):
    if not await _require_admin(callback):
        return await callback.answer()
    target_id = int(callback.data.split(":")[-1])
    await crud.set_user_banned(target_id, True)
    await callback.message.answer(f"🚫 Foydalanuvchi {target_id} bloklandi. Endi bot bilan ishlay olmaydi.")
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
        "📊 Statistika:\n"
        f"👥 Jami foydalanuvchilar: {total_users}\n"
        f"✅ Ro'yxatdan o'tgan: {registered}\n"
        f"🚀 Faol tasklar: {active_tasks}\n"
        f"🔐 Sessiyasi yaroqsiz: {invalid_sessions}\n"
        f"⚠️ Admin bo'lmagan guruhlar: {groups_not_admin}"
    )
    await callback.message.answer(text)
    await callback.answer()


# ---------- 📡 Navbat holati (6B.6-bo'lim) ----------

@router.callback_query(F.data == "admin:queue")
async def show_queue_status(callback: CallbackQuery):
    if not await _require_admin(callback):
        return await callback.answer()

    pool = await create_pool(RedisSettings.from_dsn(settings.REDIS_URL))
    try:
        queued = await pool.queued_jobs()
        text = f"📡 Navbat holati:\nKutayotgan job'lar: {len(queued)}"
    finally:
        await pool.close()

    await callback.message.answer(text)
    await callback.answer()
