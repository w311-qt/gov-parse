"""
Единая точка запуска Tender Intelligence Bot.

Запуск:
    .venv\\Scripts\\python.exe run.py

FastAPI (отдельно):
    .venv\\Scripts\\python.exe -m uvicorn app.api.main:app --reload

Если токен Telegram не задан — бот не стартует, но планировщик
продолжает работать (ingest + аналитика, логирование результатов).
"""
from __future__ import annotations

import asyncio
import logging

from app.config import settings
from app.db.session import init_db
from app.logging_conf import setup_logging

setup_logging(settings.log_level)
logger = logging.getLogger(__name__)


async def _main() -> None:
    from app.bot.main import build_bot
    from app.bot.notifier import NullNotifier, TelegramNotifier
    from app.scheduler import build_scheduler

    init_db()
    logger.info("База данных инициализирована")

    bot = build_bot()
    notifier = TelegramNotifier(bot) if bot else NullNotifier()

    scheduler = build_scheduler(notifier=notifier)
    scheduler.start()
    logger.info("Планировщик запущен")

    if bot:
        from aiogram import Dispatcher
        from app.bot.handlers import router

        dp = Dispatcher()
        dp.include_router(router)
        logger.info("Запуск Telegram-бота (polling)...")
        try:
            await dp.start_polling(bot)
        finally:
            await bot.session.close()
    else:
        logger.info("Бот не запущен (нет токена). Планировщик работает. Ctrl+C для остановки.")
        try:
            while True:
                await asyncio.sleep(60)
        except asyncio.CancelledError:
            pass
    scheduler.shutdown(wait=False)
    logger.info("Остановлен.")


if __name__ == "__main__":
    try:
        asyncio.run(_main())
    except KeyboardInterrupt:
        logger.info("Прервано пользователем.")
