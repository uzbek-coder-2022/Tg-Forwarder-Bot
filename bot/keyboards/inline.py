"""
Inline tugmalar — callback_data izchil struktura bilan: `namespace:action:id` (10-bo'lim).
"""
from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


def confirm_cancel_kb(confirm_data: str, cancel_data: str = "common:cancel") -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Tasdiqlash", callback_data=confirm_data)
    builder.button(text="❌ Bekor qilish", callback_data=cancel_data)
    builder.adjust(2)
    return builder.as_markup()


def main_menu_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="➕ Yangi vazifa", callback_data="task:new")
    builder.button(text="📋 Mening vazifalarim", callback_data="task:list")
    builder.adjust(1)
    return builder.as_markup()


def delivery_method_kb() -> InlineKeyboardMarkup:
    """Yetkazish usulini tanlash — 📢 kanal/guruhga yoki 🤖 botning o'zi orqali (menga yuborish)."""
    builder = InlineKeyboardBuilder()
    builder.button(text="📢 Kanal/guruhga ko'chirish", callback_data="task:delivery:channel")
    builder.button(text="🤖 Menga yuborish (o'zim ko'chiraman)", callback_data="task:delivery:bot_dm")
    builder.button(text="❌ Bekor qilish", callback_data="common:cancel")
    builder.adjust(1)
    return builder.as_markup()


def mode_selection_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="🔢 ID oralig'i", callback_data="task:mode:id_range")
    builder.button(text="📆 Oxirgi N ta xabar", callback_data="task:mode:interval")
    builder.adjust(1)
    return builder.as_markup()


def range_type_kb() -> InlineKeyboardMarkup:
    """Boshlang'ich ID kiritilgandan keyin — oxiri qanday belgilanishini tanlash."""
    builder = InlineKeyboardBuilder()
    builder.button(text="🔢 Postlar sonini kiritaman", callback_data="task:rangetype:count")
    builder.button(text="🎯 Oxirgi post ID/link kiritaman", callback_data="task:rangetype:until")
    builder.button(text="❌ Bekor qilish", callback_data="common:cancel")
    builder.adjust(1)
    return builder.as_markup()


def dry_run_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ To'g'ri, boshlash", callback_data="task:dryrun:accept")
    builder.button(text="🔁 Manba/oraliqni o'zgartirish", callback_data="task:dryrun:retry")
    builder.button(text="❌ Bekor qilish", callback_data="common:cancel")
    builder.adjust(1)
    return builder.as_markup()


def task_control_kb(task_id: str, status: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if status == "running":
        builder.button(text="⏸ To'xtatish", callback_data=f"task:pause:{task_id}")
    elif status in ("paused", "interrupted"):
        builder.button(text="▶️ Davom ettirish", callback_data=f"task:resume:{task_id}")
    builder.adjust(1)
    return builder.as_markup()


def groups_list_kb(groups: list[tuple[int, str, bool]]) -> InlineKeyboardMarkup:
    """`groups` — (group_id, ko'rsatiladigan nom, is_active) uchtaliklari ro'yxati."""
    builder = InlineKeyboardBuilder()
    for group_id, label, is_active in groups:
        toggle_text = f"⛔ Faolsizlantirish: {label}" if is_active else f"✅ Faollashtirish: {label}"
        builder.button(text=toggle_text, callback_data=f"admin:groups:toggle:{group_id}")
        builder.button(text=f"🗑 O'chirish: {label}", callback_data=f"admin:groups:remove:{group_id}")
    builder.adjust(1)
    return builder.as_markup()


def blocked_chats_menu_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="➕ Kanal/guruh qo'shish", callback_data="admin:blocked:add")
    builder.button(text="📃 Ro'yxat / o'chirish", callback_data="admin:blocked:list")
    builder.adjust(1)
    return builder.as_markup()


def blocked_chats_list_kb(chats: list[tuple[int, str]]) -> InlineKeyboardMarkup:
    """`chats` — (chat_id, ko'rsatiladigan nom) juftliklari ro'yxati."""
    builder = InlineKeyboardBuilder()
    for chat_id, label in chats:
        builder.button(text=f"❌ {label}", callback_data=f"admin:blocked:remove:{chat_id}")
    builder.adjust(1)
    return builder.as_markup()


def back_only_kb() -> InlineKeyboardMarkup:
    """Faqat 'Bosh sahifaga' tugmasi — dinamik ro'yxatsiz oynalar uchun (statistika, navbat va h.k.)."""
    builder = InlineKeyboardBuilder()
    builder.button(text="🔙 Bosh sahifaga", callback_data="admin:home")
    return builder.as_markup()


def with_back(markup: InlineKeyboardMarkup) -> InlineKeyboardMarkup:
    """Mavjud klaviaturaga pastki qatorda 'Bosh sahifaga' tugmasini qo'shadi (bitta panel UX uchun)."""
    markup.inline_keyboard.append(
        [InlineKeyboardButton(text="🔙 Bosh sahifaga", callback_data="admin:home")]
    )
    return markup


def admin_panel_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="👥 Adminlar", callback_data="admin:admins")
    builder.button(text="🏠 Guruhlar", callback_data="admin:groups")
    builder.button(text="🚫 Taqiqlangan kanal/guruh", callback_data="admin:blocked")
    builder.button(text="⚙️ Sozlamalar", callback_data="admin:settings")
    builder.button(text="🚫 Bloklash", callback_data="admin:ban")
    builder.button(text="📊 Statistika", callback_data="admin:stats")
    builder.button(text="📡 Navbat holati", callback_data="admin:queue")
    builder.button(text="📜 Faoliyat jurnali", callback_data="admin:activity")
    builder.adjust(2)
    return builder.as_markup()