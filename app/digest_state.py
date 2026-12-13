"""Durable-хранилище отметки «последний показанный тендер» на пользователя.

Используется командой /digest, чтобы показывать только тендеры, появившиеся
после прошлого запроса. Храним в JSON, чтобы переживать рестарты (иначе после
перезапуска /digest вывалил бы всю базу). Ключ — chat_id, значение — max id тендера.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

_DATA_DIR = Path("data")
_FILE = _DATA_DIR / "digest_state.json"


def _load() -> dict:
    try:
        if _FILE.exists():
            text = _FILE.read_text(encoding="utf-8").strip()
            if text:
                return json.loads(text)
    except Exception as exc:
        logger.warning("Не удалось прочитать %s: %s", _FILE, exc)
    return {}


def _save(data: dict) -> None:
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    _FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _key(chat_id: int, kind: str) -> str:
    """Ключ хранилища: chat_id для основной ленты, chat_id:kind для остальных.

    Без kind ключ совпадает со старой схемой — отметки /digest переживают апгрейд.
    """
    return str(chat_id) if not kind else f"{chat_id}:{kind}"


def get_last_seen(chat_id: int, kind: str = "") -> int:
    """Максимальный id тендера, уже показанный пользователю (0 если не было).

    kind разделяет независимые ленты (напр. "done" — завершённые процедуры).
    """
    val = _load().get(_key(chat_id, kind), 0)
    return int(val) if isinstance(val, (int, str)) and str(val).isdigit() else 0


def set_last_seen(chat_id: int, tender_id: int, kind: str = "") -> None:
    data = _load()
    data[_key(chat_id, kind)] = int(tender_id)
    _save(data)
