"""arq job funksiyalari — worker process ichida bajariladi (bot process emas!)."""
from __future__ import annotations

from loguru import logger

from bot.config import settings
from bot.db import crud
from bot.db.models import TaskStatus
from bot.services import cleanup_service, forward_service


async def forward_task_job(ctx: dict, task_id: str) -> None:
    """Bitta forward vazifasini bajaradi (6B.3-bo'lim)."""
    task = await crud.get_task(task_id)
    if task is None:
        logger.warning(f"task={task_id} bazada topilmadi, o'tkazib yuboriladi")
        return
    if task.status == TaskStatus.CANCELLED:
        return

    # Foydalanuvchi darajasidagi concurrency-limit (6B.4-bo'lim)
    running_count = await crud.count_running_tasks_for_user(task.user_id)
    if running_count >= settings.MAX_CONCURRENT_TASKS_PER_USER:
        # Job'ni qayta navbatga kechiktirib qo'yamiz
        await ctx["redis"].enqueue_job("forward_task_job", task_id=task_id, _defer_by=30, _job_id=task_id)
        return

    await crud.update_task_status(task_id, TaskStatus.RUNNING)
    try:
        result = await forward_service.run(task)
        await crud.update_task_status(task_id, result.status, reason=result.reason)
    except Exception as exc:  # noqa: BLE001
        logger.exception(f"task={task_id} kutilmagan xatolik")
        await crud.update_task_status(task_id, TaskStatus.FAILED, reason=str(exc))


async def cleanup_stale_files_job(ctx: dict) -> None:
    """Davriy tozalash — cron orqali (APScheduler ishlatilmaydi, yagona mexanizm)."""
    removed = await cleanup_service.remove_orphan_dirs()
    if removed:
        logger.info(f"Davriy tozalash: {removed} ta egasiz papka o'chirildi")
