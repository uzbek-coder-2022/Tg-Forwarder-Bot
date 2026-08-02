"""Async SQLAlchemy engine va session-factory."""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from bot.config import settings

engine: AsyncEngine = create_async_engine(settings.postgres_dsn, pool_pre_ping=True, pool_size=10, max_overflow=5)

async_session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


@asynccontextmanager
async def get_session() -> AsyncIterator[AsyncSession]:
    """
    Standart foydalanish:
        async with get_session() as session:
            ...
    Xatolik bo'lsa avtomatik rollback, muvaffaqiyatli bo'lsa avtomatik commit.
    """
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
