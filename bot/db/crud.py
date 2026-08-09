"""
Bazaviy CRUD funksiyalari.

Har bir funksiya o'zining sessiyasi bilan ishlaydi (`get_session()` orqali) —
handlerlar va worker job'lar bevosita SQLAlchemy query yozmasdan, shu
funksiyalarni chaqiradi.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from bot.db.database import get_session
from bot.db.models import (
    ActivityLog,
    Admin,
    AdminRole,
    AllowedGroup,
    BlockedChat,
    BotSetting,
    DeliveryMethod,
    ForwardLog,
    ForwardTask,
    LogStatus,
    TaskStatus,
    User,
    UserCredentials,
)
from bot.services.crypto_service import crypto_service


# ---------- Users ----------

async def get_or_create_user(user_id: int, username: str | None, full_name: str | None) -> User:
    async with get_session() as session:
        user = await session.get(User, user_id)
        if user is None:
            user = User(id=user_id, username=username, full_name=full_name)
            session.add(user)
            await session.flush()
        return user


async def is_user_banned(user_id: int) -> bool:
    async with get_session() as session:
        user = await session.get(User, user_id)
        return bool(user and user.is_banned)


async def set_user_banned(user_id: int, banned: bool) -> None:
    async with get_session() as session:
        user = await session.get(User, user_id)
        if user:
            user.is_banned = banned


# ---------- Credentials (2FA parol hech qachon bu yerda saqlanmaydi) ----------

async def save_user_credentials(user_id: int, api_id: int, api_hash: str, phone: str, session_string: str) -> None:
    async with get_session() as session:
        creds = await session.get(UserCredentials, user_id)
        if creds is None:
            creds = UserCredentials(user_id=user_id)
            session.add(creds)
        creds.api_id_enc = crypto_service.encrypt(str(api_id))
        creds.api_hash_enc = crypto_service.encrypt(api_hash)
        creds.phone_enc = crypto_service.encrypt(phone)
        creds.session_string_enc = crypto_service.encrypt(session_string)
        creds.is_session_valid = True
        creds.last_health_check_at = datetime.now(timezone.utc)

        user = await session.get(User, user_id)
        if user:
            user.is_registered = True


async def get_decrypted_credentials(user_id: int) -> dict | None:
    async with get_session() as session:
        creds = await session.get(UserCredentials, user_id)
        if creds is None:
            return None
        return {
            "api_id": int(crypto_service.decrypt(creds.api_id_enc)),
            "api_hash": crypto_service.decrypt(creds.api_hash_enc),
            "phone": crypto_service.decrypt(creds.phone_enc),
            "session_string": crypto_service.decrypt(creds.session_string_enc) if creds.session_string_enc else None,
            "is_session_valid": creds.is_session_valid,
        }


async def mark_session_invalid(user_id: int) -> None:
    """Sessiya bekor/yaroqsiz bo'lganda (6-bo'lim) — session_string bazadan tozalanadi."""
    async with get_session() as session:
        creds = await session.get(UserCredentials, user_id)
        if creds:
            creds.is_session_valid = False
            creds.session_string_enc = None
        user = await session.get(User, user_id)
        if user:
            user.is_registered = False


async def delete_all_user_data(user_id: int) -> None:
    """`/delete_my_data` uchun — barcha shaxsiy ma'lumotlarni butunlay o'chiradi (2-taklif)."""
    async with get_session() as session:
        creds = await session.get(UserCredentials, user_id)
        if creds:
            await session.delete(creds)
        result = await session.execute(select(ForwardTask.id).where(ForwardTask.user_id == user_id))
        task_ids = [row[0] for row in result.all()]
        for task_id in task_ids:
            await session.execute(ForwardLog.__table__.delete().where(ForwardLog.task_id == task_id))
        await session.execute(ForwardTask.__table__.delete().where(ForwardTask.user_id == user_id))
        user = await session.get(User, user_id)
        if user:
            user.is_registered = False


# ---------- Rate limiting (1-taklif) ----------

async def count_tasks_created_today(user_id: int) -> int:
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    async with get_session() as session:
        result = await session.execute(
            select(func.count()).select_from(ForwardTask).where(
                ForwardTask.user_id == user_id, ForwardTask.created_at >= since
            )
        )
        return result.scalar_one()


async def count_running_tasks_for_user(user_id: int) -> int:
    async with get_session() as session:
        result = await session.execute(
            select(func.count()).select_from(ForwardTask).where(
                ForwardTask.user_id == user_id, ForwardTask.status == TaskStatus.RUNNING
            )
        )
        return result.scalar_one()


# ---------- Tasks ----------

async def create_task(
    user_id: int,
    source_chat_id: int,
    target_chat_id: int,
    mode: str,
    range_from: int | None,
    range_to: int | None,
    max_messages: int,
    source_title: str | None = None,
    hashtag: str | None = None,
    delivery_method: str = DeliveryMethod.TELETHON.value,
) -> ForwardTask:
    async with get_session() as session:
        task = ForwardTask(
            user_id=user_id,
            source_chat_id=source_chat_id,
            target_chat_id=target_chat_id,
            source_title=source_title,
            hashtag=hashtag,
            delivery_method=delivery_method,
            mode=mode.lower(),
            range_from=range_from,
            range_to=range_to,
            max_messages=max_messages,
            status=TaskStatus.PENDING,
        )
        session.add(task)
        await session.flush()
        await session.refresh(task)
        return task


async def get_task(task_id: uuid.UUID | str) -> ForwardTask | None:
    async with get_session() as session:
        return await session.get(ForwardTask, task_id)


async def update_task_status(
    task_id: uuid.UUID | str, status: TaskStatus, reason: str | None = None
) -> None:
    async with get_session() as session:
        task = await session.get(ForwardTask, task_id)
        if task is None:
            return
        task.status = status
        if reason:
            task.failure_reason = reason
        if status in (TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED):
            task.finished_at = datetime.now(timezone.utc)


async def update_task_progress(task_id: uuid.UUID | str, processed_count: int, last_message_id: int) -> None:
    async with get_session() as session:
        task = await session.get(ForwardTask, task_id)
        if task:
            task.processed_count = processed_count
            task.last_message_id = last_message_id


async def get_running_tasks() -> list[ForwardTask]:
    async with get_session() as session:
        result = await session.execute(select(ForwardTask).where(ForwardTask.status == TaskStatus.RUNNING))
        return list(result.scalars().all())


async def add_forward_log(
    task_id: uuid.UUID | str,
    message_id: int,
    status: LogStatus,
    grouped_id: int | None = None,
    error_text: str | None = None,
) -> None:
    async with get_session() as session:
        session.add(
            ForwardLog(
                task_id=task_id,
                message_id=message_id,
                grouped_id=grouped_id,
                status=status,
                error_text=error_text,
            )
        )


# ---------- Taqiqlangan kanal/guruhlar (bloklist) ----------

async def add_blocked_chat(chat_id: int, title: str | None, reason: str | None, added_by: int) -> None:
    async with get_session() as session:
        existing = await session.get(BlockedChat, chat_id)
        if existing is None:
            session.add(BlockedChat(chat_id=chat_id, title=title, reason=reason, added_by=added_by))
        else:
            existing.title = title
            existing.reason = reason


async def remove_blocked_chat(chat_id: int) -> bool:
    async with get_session() as session:
        chat = await session.get(BlockedChat, chat_id)
        if chat is None:
            return False
        await session.delete(chat)
        return True


async def is_chat_blocked(chat_id: int) -> BlockedChat | None:
    async with get_session() as session:
        return await session.get(BlockedChat, chat_id)


async def list_blocked_chats() -> list[BlockedChat]:
    async with get_session() as session:
        result = await session.execute(select(BlockedChat).order_by(BlockedChat.added_at.desc()))
        return list(result.scalars().all())


# ---------- Admins / Groups / Settings ----------

async def is_admin(user_id: int) -> bool:
    from bot.config import settings as app_settings

    if user_id == app_settings.SUPER_ADMIN_ID:
        return True
    async with get_session() as session:
        admin = await session.get(Admin, user_id)
        return admin is not None


async def list_admin_ids() -> list[int]:
    """SUPER_ADMIN_ID + `admins` jadvalidagi barcha ID'lar — bot komandalar menyusini sozlash uchun."""
    from bot.config import settings as app_settings

    async with get_session() as session:
        result = await session.execute(select(Admin.user_id))
        ids = {row[0] for row in result.all()}
    ids.add(app_settings.SUPER_ADMIN_ID)
    return list(ids)


async def add_admin(user_id: int, added_by: int, role: AdminRole = AdminRole.ADMIN) -> None:
    async with get_session() as session:
        session.add(Admin(user_id=user_id, role=role, added_by=added_by))


async def remove_admin(user_id: int) -> None:
    async with get_session() as session:
        admin = await session.get(Admin, user_id)
        if admin:
            await session.delete(admin)


async def upsert_group(group_id: int, title: str | None, bot_is_admin: bool, added_by: int | None = None) -> bool:
    """
    MUHIM: yangi guruh yozuvi yaratilganda `is_active=False` bilan boshlanadi —
    ya'ni bot biror guruhga qo'shilishi bilan o'sha guruh AVTOMATIK ravishda
    "ruxsat etilgan" bo'lib qolmaydi. Uni faollashtirish faqat super admin/admin
    tomonidan admin panel orqali ongli ravishda amalga oshiriladi (`set_group_active`).
    Mavjud guruh uchun esa faqat `title`/`bot_is_admin` yangilanadi, `is_active`
    holati o'zgartirilmaydi (allaqachon faollashtirilgan bo'lsa — faol qoladi).

    Qaytadi: `True` — agar bu YANGI guruh bo'lsa (birinchi marta qo'shilsa),
    `False` — agar guruh allaqachon mavjud bo'lib, faqat yangilangan bo'lsa.
    """
    async with get_session() as session:
        group = await session.get(AllowedGroup, group_id)
        if group is None:
            group = AllowedGroup(
                group_id=group_id, title=title, bot_is_admin=bot_is_admin, added_by=added_by, is_active=False
            )
            session.add(group)
            return True
        else:
            group.title = title
            group.bot_is_admin = bot_is_admin
            return False


async def set_group_active(group_id: int, active: bool) -> bool:
    """Super admin/admin tomonidan guruhni ongli ravishda faollashtirish/faolsizlantirish."""
    async with get_session() as session:
        group = await session.get(AllowedGroup, group_id)
        if group is None:
            return False
        group.is_active = active
        return True


async def list_active_group_ids() -> list[int]:
    """Faqat faollashtirilgan (super admin tasdiqlagan) guruhlar ID'lari."""
    async with get_session() as session:
        result = await session.execute(select(AllowedGroup.group_id).where(AllowedGroup.is_active == True))  # noqa: E712
        return [row[0] for row in result.all()]


async def list_all_groups() -> list[AllowedGroup]:
    async with get_session() as session:
        result = await session.execute(select(AllowedGroup).order_by(AllowedGroup.added_at.desc()))
        return list(result.scalars().all())


async def remove_group(group_id: int) -> bool:
    """Guruhni ruxsat etilganlar ro'yxatidan olib tashlaydi — shu guruh a'zolari endi botdan foydalana olmaydi."""
    async with get_session() as session:
        group = await session.get(AllowedGroup, group_id)
        if group is None:
            return False
        await session.delete(group)
        return True


async def is_group_allowed(group_id: int) -> bool:
    async with get_session() as session:
        group = await session.get(AllowedGroup, group_id)
        return bool(group and group.is_active)


async def get_setting(key: str, default: str | None = None) -> str | None:
    async with get_session() as session:
        setting = await session.get(BotSetting, key)
        return setting.value if setting else default


async def set_setting(key: str, value: str) -> None:
    async with get_session() as session:
        setting = await session.get(BotSetting, key)
        if setting is None:
            session.add(BotSetting(key=key, value=value))
        else:
            setting.value = value


# ---------- Faoliyat jurnali ("kim nima qilayotganini kuzatish") ----------

async def log_activity(user_id: int, action: str, details: str | None = None) -> None:
    """Har bir muhim amal shu yerga yoziladi — admin panelda ko'riladi."""
    async with get_session() as session:
        session.add(ActivityLog(user_id=user_id, action=action, details=details))


async def get_recent_activity(limit: int = 20) -> list[ActivityLog]:
    async with get_session() as session:
        result = await session.execute(
            select(ActivityLog).order_by(ActivityLog.created_at.desc()).limit(limit)
        )
        return list(result.scalars().all())