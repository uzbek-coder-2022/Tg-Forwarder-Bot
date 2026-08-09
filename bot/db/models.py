"""
SQLAlchemy 2.0 (async) ORM modellari.

Diqqat: `user_credentials` jadvalida 2FA parol uchun ustun ATAYIN yo'q —
u hech qachon bazaga yozilmaydi (xavfsizlik qarori, plan.md 8-taklif).
"""
from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Enum, ForeignKey, Integer, LargeBinary, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class TaskStatus(str, enum.Enum):
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    INTERRUPTED = "interrupted"
    CANCELLED = "cancelled"


class TaskMode(str, enum.Enum):
    ID_RANGE = "id_range"
    INTERVAL = "interval"


class DeliveryMethod(str, enum.Enum):
    """Yangi taklif: xabar qayerga yetkaziladi — kanal/guruhga (Telethon) yoki bot orqali foydalanuvchining o'ziga."""
    TELETHON = "telethon"  # to'g'ridan-to'g'ri kanal/guruhga (Telethon userbot orqali)
    BOT_DM = "bot_dm"      # bot o'zi foydalanuvchining shaxsiy chatiga yuboradi


class AdminRole(str, enum.Enum):
    SUPER_ADMIN = "super_admin"
    ADMIN = "admin"


class LogStatus(str, enum.Enum):
    OK = "ok"
    SKIPPED = "skipped"
    ERROR = "error"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)  # Telegram user_id
    username: Mapped[str | None] = mapped_column(String(255), nullable=True)
    full_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_registered: Mapped[bool] = mapped_column(Boolean, default=False)
    is_banned: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    credentials: Mapped["UserCredentials | None"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    tasks: Mapped[list["ForwardTask"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class UserCredentials(Base):
    """Barcha maydonlar Fernet bilan shifrlangan holda saqlanadi (bytea)."""

    __tablename__ = "user_credentials"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), primary_key=True)
    api_id_enc: Mapped[bytes] = mapped_column(LargeBinary)
    api_hash_enc: Mapped[bytes] = mapped_column(LargeBinary)
    phone_enc: Mapped[bytes] = mapped_column(LargeBinary)
    session_string_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    is_session_valid: Mapped[bool] = mapped_column(Boolean, default=True)
    last_health_check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    user: Mapped["User"] = relationship(back_populates="credentials")


class ForwardTask(Base):
    __tablename__ = "forward_tasks"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"))
    source_chat_id: Mapped[int] = mapped_column(BigInteger)
    target_chat_id: Mapped[int] = mapped_column(BigInteger)
    source_title: Mapped[str | None] = mapped_column(String(255), nullable=True)  # atributsiya uchun
    hashtag: Mapped[str | None] = mapped_column(String(64), nullable=True)  # har bir postga qo'shiladigan hashtag
    delivery_method: Mapped[DeliveryMethod] = mapped_column(
        Enum(DeliveryMethod, name="delivery_method", values_callable=lambda obj: [e.value for e in obj]),
        default=DeliveryMethod.TELETHON,
    )
    mode: Mapped[TaskMode] = mapped_column(
        Enum(TaskMode, name="task_mode", values_callable=lambda obj: [e.value for e in obj])
    )
    range_from: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    range_to: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    max_messages: Mapped[int] = mapped_column(Integer)
    status: Mapped[TaskStatus] = mapped_column(
        Enum(TaskStatus, name="task_status", values_callable=lambda obj: [e.value for e in obj]),
        default=TaskStatus.PENDING
    )
    processed_count: Mapped[int] = mapped_column(Integer, default=0)
    last_message_id: Mapped[int | None] = mapped_column(
        BigInteger, nullable=True
    )  # crash-safe davom ettirish uchun (6B.5)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user: Mapped["User"] = relationship(back_populates="tasks")
    logs: Mapped[list["ForwardLog"]] = relationship(back_populates="task", cascade="all, delete-orphan")


class ForwardLog(Base):
    __tablename__ = "forward_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("forward_tasks.id"))
    message_id: Mapped[int] = mapped_column(BigInteger)
    grouped_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)  # albom bo'lsa
    status: Mapped[LogStatus] = mapped_column(
        Enum(LogStatus, name="log_status", values_callable=lambda obj: [e.value for e in obj])
    )
    error_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    task: Mapped["ForwardTask"] = relationship(back_populates="logs")


class Admin(Base):
    __tablename__ = "admins"

    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    role: Mapped[AdminRole] = mapped_column(
        Enum(AdminRole, name="admin_role", values_callable=lambda obj: [e.value for e in obj])
    )
    added_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AllowedGroup(Base):
    __tablename__ = "allowed_groups"

    group_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    bot_is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    added_by: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BlockedChat(Base):
    """
    Taqiqlangan kanal/guruhlar ro'yxati — admin qo'shadi/o'chiradi.

    Bu yerga kiritilgan chat_id'dan (yoki unga) hech kim, hech qanday holatda
    ko'chirish/forward qila olmaydi — hatto o'sha kanalga real a'zo bo'lsa ham.
    Asosiy maqsad: adminning shaxsiy/himoyalangan kanalini forward orqali
    ko'chirilishidan himoya qilish.
    """

    __tablename__ = "blocked_chats"

    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    added_by: Mapped[int] = mapped_column(BigInteger)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BotSetting(Base):
    """Key-value ko'rinishidagi dinamik sozlamalar — admin panel orqali o'zgartiriladi."""

    __tablename__ = "bot_settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ActivityLog(Base):
    """
    Faoliyat jurnali — "kim nima qilayotganini kuzatish" uchun.

    Har bir muhim amal (task yaratish, admin amallari, /delete_my_data va h.k.)
    shu yerga yoziladi. Admin panelda `📜 Faoliyat jurnali` orqali ko'riladi.
    """

    __tablename__ = "activity_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BigInteger)
    action: Mapped[str] = mapped_column(String(64))  # masalan: "task_created", "admin_added", "chat_blocked"
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())