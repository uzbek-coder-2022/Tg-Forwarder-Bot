"""
Vaqtinchalik fayl/papkalarni tozalash + crash-safe reconciliation (7 va 6B.5-bo'limlar).

- `remove_orphan_dirs()` — startup va davriy (arq cron) chaqiriladi.
- `reconcile_running_tasks()` — bot/worker qayta ishga tushganda, DB'da `running`
  bo'lgan, lekin Redis'da mos job topilmagan tasklarni tiklaydi.
"""
from __future__ import annotations

import os
import time

from arq import ArqRedis
from loguru import logger

from bot.config import settings
from bot.db import crud
from bot.db.models import TaskStatus


async def remove_orphan_dirs() -> int:
    """`downloads_tmp/` ichidagi muddati o'tgan/egasiz papkalarni o'chiradi. Nechta papka o'chirilganini qaytaradi."""
    base_dir = settings.TMP_DOWNLOAD_DIR
    if not os.path.isdir(base_dir):
        return 0

    max_age_seconds = settings.STALE_FILE_MAX_AGE_HOURS * 3600
    now = time.time()
    removed = 0

    for entry in os.listdir(base_dir):
        path = os.path.join(base_dir, entry)
        if not os.path.isdir(path):
            continue
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            continue
        if now - mtime > max_age_seconds:
            import shutil

            shutil.rmtree(path, ignore_errors=True)
            removed += 1
            logger.info(f"Egasiz vaqtinchalik papka tozalandi: {path}")

    return removed


async def reconcile_running_tasks(arq_pool: ArqRedis) -> int:
    """
    Server qayta ishga tushganda, `running` statusidagi tasklarni Redis job holati
    bilan solishtiradi. Job topilmasa — qayta navbatga qo'yadi.
    """
    running_tasks = await crud.get_running_tasks()
    requeued = 0

    for task in running_tasks:
        job = await arq_pool.job(str(task.id))
        status = await job.status() if job else None

        if status is None or status.name in ("not_found",):
            # Job Redis'da yo'q — worker qulagan, qayta navbatga qo'yamiz
            await crud.update_task_status(task.id, TaskStatus.PENDING)
            await arq_pool.enqueue_job("forward_task_job", task_id=str(task.id), _job_id=str(task.id))
            requeued += 1
            logger.warning(f"task={task.id}: worker qulagani aniqlandi, qayta navbatga qo'yildi")

    return requeued
