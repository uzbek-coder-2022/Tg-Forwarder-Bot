"""arq queue — producer tomoni (bot process). Worker tomoni: bot/worker/tasks.py"""
from __future__ import annotations

from arq import ArqRedis, create_pool
from arq.connections import RedisSettings

from bot.config import settings

_pool: ArqRedis | None = None


async def get_pool() -> ArqRedis:
    global _pool
    if _pool is None:
        _pool = await create_pool(RedisSettings.from_dsn(settings.REDIS_URL))
    return _pool


async def enqueue_forward_task(task_id: str) -> None:
    """
    `_job_id=task_id` — bir xil task ikki marta navbatga tushib qolmasligi uchun
    (arq shu ID bilan job allaqachon mavjud bo'lsa, jim o'tkazib yuboradi).
    """
    pool = await get_pool()
    await pool.enqueue_job("forward_task_job", task_id=task_id, _job_id=task_id)


async def close_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None
