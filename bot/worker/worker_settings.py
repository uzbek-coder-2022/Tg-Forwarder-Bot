"""arq WorkerSettings — `arq bot.worker.worker_settings.WorkerSettings` orqali ishga tushiriladi."""
from __future__ import annotations

from arq import cron
from arq.connections import RedisSettings

from bot.config import settings
from bot.worker.tasks import cleanup_stale_files_job, forward_task_job


class WorkerSettings:
    functions = [forward_task_job]
    cron_jobs = [cron(cleanup_stale_files_job, minute={0, 30})]  # har 30 daqiqada
    redis_settings = RedisSettings.from_dsn(settings.REDIS_URL)
    max_jobs = settings.WORKER_CONCURRENCY
    job_timeout = settings.JOB_TIMEOUT_SECONDS
    max_tries = settings.JOB_MAX_TRIES
