"""
Worker kirish nuqtasi.

Odatda to'g'ridan-to'g'ri `arq bot.worker.worker_settings.WorkerSettings` buyrug'i
ishlatiladi (docker-compose.yml'da shunday). Bu fayl — muqobil/qo'lda ishga
tushirish uchun qulaylik.
"""
from __future__ import annotations

from arq.worker import run_worker

from bot.worker.worker_settings import WorkerSettings

if __name__ == "__main__":
    run_worker(WorkerSettings)
