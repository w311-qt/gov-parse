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


def build_dispatcher():
    """Создаёт Dispatcher с FSM-хранилищем и всеми роутерами.

    Единая точка сборки — используется и run_bot(), и run.py, чтобы /filters
    (inline-кнопки + FSM) работали везде одинаково.
    """
    from aiogram import Dispatcher
    from aiogram.fsm.storage.memory import MemoryStorage
    from app.bot.handlers import router
    from app.bot.filters_ui import router as filters_router

    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(filters_router)  # FSM-набор фильтров — раньше общих хендлеров
    dp.include_router(router)
    dp.startup.register(_set_bot_commands)
    return dp


async def _set_bot_commands(bot) -> None:
    """Регистрирует подсказки команд в меню «/» Telegram (видны всем)."""
    from aiogram.types import BotCommand

    commands = [
        BotCommand(command="start", description="🚀 Начало и меню"),
        BotCommand(command="digest", description="🔔 Новые тендеры с прошлого раза"),
        BotCommand(command="new", description="🆕 Последние 10 тендеров"),
        BotCommand(command="today", description="📅 Тендеры за сегодня"),
        BotCommand(command="done", description="✅ Завершённые процедуры"),
        BotCommand(command="filters", description="🎛 Настроить фильтры"),
        BotCommand(command="guide", description="📖 Пошаговая инструкция"),
        BotCommand(command="status", description="📊 Состояние системы"),
        BotCommand(command="tender", description="🔎 Карточка тендера по id/номеру"),
        BotCommand(command="candidates", description="🏆 Исполнители тендера"),
        BotCommand(command="contacts", description="📇 Контакты компании по ИНН"),
        BotCommand(command="help", description="❓ Справка"),
    ]
    try:
        await bot.set_my_commands(commands)
        logger.info("Команды бота зарегистрированы (%d шт.)", len(commands))
    except Exception as exc:
        logger.warning("Не удалось зарегистрировать команды: %s", exc)


async def run_bot() -> None:
    """Запускает long-polling бота. Без токена — просто выходит."""
    bot = build_bot()
    if bot is None:
        logger.error("Бот не запущен: нет токена")
        return

    dp = build_dispatcher()

    logger.info("Запуск Telegram-бота (polling)...")
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()
