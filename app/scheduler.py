"""Планировщик: периодический запуск пайплайна через APScheduler."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.config import settings

logger = logging.getLogger(__name__)


def build_scheduler(notifier=None) -> AsyncIOScheduler:
    """
    Создаёт AsyncIOScheduler с задачами:
      - pipeline: мониторинг извещений (всегда)
      - history: ингест контрактов (если settings.history_enabled)
    Первый запуск обеих задач — немедленно.
    """
    from app.pipeline import run_pipeline, run_history_ingest

    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        run_pipeline,
        trigger=IntervalTrigger(seconds=settings.poll_interval_seconds),
        kwargs={"notifier": notifier},
        next_run_time=datetime.now(tz=timezone.utc),
        id="pipeline",
        name="Пайплайн тендеров",
        max_instances=1,
        coalesce=True,
        misfire_grace_time=300,
    )
    logger.info(
        "Планировщик: pipeline интервал=%ds", settings.poll_interval_seconds
    )

    if settings.history_enabled:
        # Старт истории сдвигаем на +15с, чтобы не конкурировать с первым
        # запуском монитора (синхронный httpx внутри async-job'а кратко
        # блокирует event loop). Щедрый misfire_grace_time — чтобы опоздавший
        # из-за занятости loop запуск всё равно выполнился, а не отбрасывался.
        scheduler.add_job(
            run_history_ingest,
            trigger=IntervalTrigger(seconds=settings.history_interval_seconds),
            next_run_time=datetime.now(tz=timezone.utc) + timedelta(seconds=15),
            id="history",
            name="Исторический ингест контрактов",
            max_instances=1,
            coalesce=True,
            misfire_grace_time=3600,
        )
        logger.info(
            "Планировщик: history интервал=%ds", settings.history_interval_seconds
        )

    return scheduler
