"""
Markazlashtirilgan konfiguratsiya.

Barcha muhit o'zgaruvchilari shu yerda, bitta joyda o'qiladi va validatsiya qilinadi.
Hech qaysi modul to'g'ridan-to'g'ri os.environ ni o'qimasligi kerak — faqat shu
`settings` obyekti orqali.
"""
from __future__ import annotations

from functools import lru_cache

from pydantic import Field, PostgresDsn, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- Bot ---
    BOT_TOKEN: str
    SUPER_ADMIN_ID: int
    ADMIN_ALERT_CHAT_ID: int | None = None
    ALERT_THROTTLE_SECONDS: int = 600

    # --- PostgreSQL ---
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: str = "tgforwarder"
    POSTGRES_USER: str = "tgforwarder"
    POSTGRES_PASSWORD: str = ""

    # --- Redis / Queue ---
    REDIS_URL: str = "redis://localhost:6379/0"
    WORKER_CONCURRENCY: int = 5
    JOB_TIMEOUT_SECONDS: int = 3600
    JOB_MAX_TRIES: int = 3

    # --- Lokal Telegram Bot API server (2GB fayllar uchun) ---
    BOT_API_ID: int | None = None
    BOT_API_HASH: str | None = None
    BOT_API_SERVER_URL: str | None = None  # masalan http://telegram-bot-api:8081
    BOT_API_LOCAL_DATA_DIR: str = "/var/lib/telegram-bot-api"
    MAX_TELEGRAM_FILE_SIZE_MB: int = 2000

    # --- Shifrlash ---
    MASTER_ENCRYPTION_KEY: str  # Fernet.generate_key() natijasi (base64, 44 belgi)

    # --- Vaqtinchalik fayllar ---
    TMP_DOWNLOAD_DIR: str = "./downloads_tmp"
    CLEANUP_INTERVAL_MINUTES: int = 60
    STALE_FILE_MAX_AGE_HOURS: int = 6

    # --- Standart limitlar (bot_settings jadvali orqali admin bu qiymatlarni keyinchalik o'zgartiradi) ---
    DEFAULT_MAX_MESSAGES_PER_TASK: int = 500
    MAX_CONCURRENT_TASKS_PER_USER: int = 1
    DELAY_BETWEEN_MESSAGES_SEC: float = 2.0
    MAX_TASKS_PER_DAY: int = 10

    # --- Logging ---
    LOG_LEVEL: str = "INFO"
    LOG_DIR: str = "./logs"

    @field_validator("MASTER_ENCRYPTION_KEY")
    @classmethod
    def _validate_fernet_key(cls, v: str) -> str:
        # Fernet kaliti har doim 44 belgili base64 satr bo'lishi kerak.
        if len(v) != 44:
            raise ValueError(
                "MASTER_ENCRYPTION_KEY noto'g'ri uzunlikda. "
                "python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\" "
                "orqali yangi kalit generatsiya qiling."
            )
        return v

    @property
    def postgres_dsn(self) -> str:
        return (
            f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @property
    def max_file_size_bytes(self) -> int:
        return self.MAX_TELEGRAM_FILE_SIZE_MB * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    """Settings faqat bir marta o'qiladi va keshlanadi."""
    return Settings()  # type: ignore[call-arg]


settings = get_settings()
