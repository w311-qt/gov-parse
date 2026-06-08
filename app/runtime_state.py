"""Хранение runtime-метаданных пайплайна (без БД, только в памяти)."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

_last_monitor_run: Optional[datetime] = None
_last_history_run: Optional[datetime] = None


def touch_monitor() -> None:
    """Обновить метку времени последнего запуска монитора."""
    global _last_monitor_run
    _last_monitor_run = datetime.now()


def touch_history() -> None:
    """Обновить метку времени последнего исторического ингеста."""
    global _last_history_run
    _last_history_run = datetime.now()


def get_last_monitor() -> Optional[datetime]:
    """Вернуть время последнего запуска монитора (None если не запускался)."""
    return _last_monitor_run


def get_last_history() -> Optional[datetime]:
    """Вернуть время последнего исторического ингеста (None если не запускался)."""
    return _last_history_run
