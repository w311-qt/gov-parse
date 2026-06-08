"""Уведомитель: рассылка HTML-сообщений администраторам бота."""
from __future__ import annotations

import logging

from app.config import settings

logger = logging.getLogger(__name__)


class TelegramNotifier:
    """Рассылает сообщения всем администраторам."""

    def __init__(self, bot) -> None:
        self._bot = bot
        self._recipients: list[int] = settings.admin_ids

    async def broadcast(self, html: str) -> None:
        if not self._bot or not self._recipients:
            logger.info("TelegramNotifier: нет бота или получателей, пропускаем")
            return
        for uid in self._recipients:
            try:
                await self._bot.send_message(
                    uid, html,
                    parse_mode="HTML",
                    disable_web_page_preview=True,
                )
            except Exception as exc:
                logger.error("Ошибка отправки user_id=%d: %s", uid, exc)


class NullNotifier:
    """Заглушка уведомителя (для тестов и запуска без токена)."""

    async def broadcast(self, html: str) -> None:
        logger.debug("NullNotifier.broadcast: %d символов", len(html))
