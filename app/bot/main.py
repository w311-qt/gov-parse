"""Точка входа Telegram-бота (aiogram v3)."""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def build_bot():
    """Создаёт aiogram Bot или None если токен не задан."""
    from app.config import settings
    if not settings.telegram_bot_token:
        logger.warning("TELEGRAM_BOT_TOKEN не задан — бот не запущен")
        return None
    try:
        from aiogram import Bot
        from aiogram.client.default import DefaultBotProperties
        return Bot(
            token=settings.telegram_bot_token,
            default=DefaultBotProperties(parse_mode="HTML"),
        )
    except Exception as exc:
        logger.error("Ошибка создания бота: %s", exc)
        return None


async def run_bot() -> None:
    """Запускает long-polling бота. Без токена — просто выходит."""
    bot = build_bot()
    if bot is None:
        logger.error("Бот не запущен: нет токена")
        return

    from aiogram import Dispatcher
    from app.bot.handlers import router

    dp = Dispatcher()
    dp.include_router(router)

    logger.info("Запуск Telegram-бота (polling)...")
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()
