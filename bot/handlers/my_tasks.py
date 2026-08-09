"""📋 Mening vazifalarim, ⏸/▶️ boshqarish, /delete_my_data (2-taklif)."""
from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select

from bot.db import crud
from bot.db.database import get_session
from bot.db.models import ForwardTask, TaskStatus
from bot.keyboards.inline import confirm_cancel_kb, task_control_kb
from bot.services import account_deletion_service, queue_service
from bot.utils.text_formatting import wrap_long_section

router = Router(name="my_tasks")

_STATUS_ICON = {
    "pending": "⏳",
    "running": "🚀",
    "paused": "⏸",
    "completed": "✅",
    "failed": "❌",
    "interrupted": "⚠️",
    "cancelled": "🚫",
}

_STATUS_LABEL = {
    "pending": "Navbatda",
    "running": "Bajarilmoqda",
    "paused": "To'xtatilgan",
    "completed": "Yakunlandi",
    "failed": "Xato",
    "interrupted": "To'xtab qolgan",
    "cancelled": "Bekor qilingan",
}


@router.message(Command("mytasks"))
@router.message(F.text == "📋 Mening vazifalarim")
async def list_my_tasks(message: Message):
    async with get_session() as session:
        result = await session.execute(
            select(ForwardTask)
            .where(ForwardTask.user_id == message.from_user.id)
            .order_by(ForwardTask.created_at.desc())
            .limit(10)
        )
        tasks = list(result.scalars().all())

    if not tasks:
        await message.answer("Hozircha vazifalaringiz yo'q. ➕ Yangi vazifa yaratish uchun /start bosing.")
        return

    for idx, task in enumerate(tasks, start=1):
        # task.status xoh Enum bo'lsin, xoh string, uni .value orqali aniq stringga o'tkazamiz
        status_str = task.status.value if hasattr(task.status, "value") else str(task.status)

        icon = _STATUS_ICON.get(status_str, "•")
        label = _STATUS_LABEL.get(status_str, status_str)
        short_id = str(task.id)[:4]

        delivery_icon = "🤖" if getattr(task, "delivery_method", None) and str(task.delivery_method).endswith("bot_dm") else "📢"
        line = f"{idx}️⃣ #{short_id} {delivery_icon} — {icon} {label} — {task.processed_count}/{task.max_messages}"
        if task.failure_reason:
            line += f" — sabab: {task.failure_reason}"

        await message.answer(line, reply_markup=task_control_kb(str(task.id), status_str))


@router.callback_query(F.data.startswith("task:pause:"))
async def pause_task(callback: CallbackQuery):
    task_id = callback.data.split(":")[-1]
    await crud.update_task_status(task_id, TaskStatus.PAUSED)
    await callback.answer("⏸ To'xtatildi")
    await callback.message.edit_reply_markup(reply_markup=task_control_kb(task_id, "paused"))


@router.callback_query(F.data.startswith("task:resume:"))
async def resume_task(callback: CallbackQuery):
    task_id = callback.data.split(":")[-1]
    await crud.update_task_status(task_id, TaskStatus.PENDING)
    await queue_service.enqueue_forward_task(task_id)
    await callback.answer("▶️ Davom ettirildi")
    await callback.message.edit_reply_markup(reply_markup=task_control_kb(task_id, "running"))


@router.message(Command("delete_my_data"))
async def delete_my_data_start(message: Message):
    text = wrap_long_section(
        "⚠️ Bu amal barcha ma'lumotlaringizni (session, sozlamalar, task tarixi) "
        "butunlay o'chiradi va qaytarib bo'lmaydi. Davom etasizmi?",
        "O'chiriladigan ma'lumotlar: API ID/HASH, telefon raqami, Telethon sessiyasi, "
        "barcha vazifalar tarixi va loglar. Telethon sessiyasi avval Telegram tomonidan "
        "ham to'g'ri bekor qilinadi (log_out), keyin bazadan o'chiriladi.",
    )
    await message.answer(**text.as_kwargs(), reply_markup=confirm_cancel_kb("account:delete:confirm"))


@router.callback_query(F.data == "account:delete:confirm")
async def delete_my_data_confirm(callback: CallbackQuery):
    await callback.message.answer("🗑 O'chirilmoqda...")
    await account_deletion_service.delete_user_account(callback.from_user.id)
    await callback.message.answer("✅ Barcha ma'lumotlaringiz o'chirildi. Xayr! 👋")
    await callback.answer()