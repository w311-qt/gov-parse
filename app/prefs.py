"""Хранение изменяемых фильтров региона/ключевых слов в JSON-файле."""
from __future__ import annotations

import json
import logging
from pathlib import Path

from app.config import settings

logger = logging.getLogger(__name__)

_DATA_DIR = Path("data")
_PREFS_FILE = _DATA_DIR / "runtime_filters.json"


def _load() -> dict:
    try:
        if _PREFS_FILE.exists():
            text = _PREFS_FILE.read_text(encoding="utf-8").strip()
            if text:
                return json.loads(text)
    except Exception as exc:
        logger.warning("Не удалось прочитать %s: %s — используются defaults", _PREFS_FILE, exc)
    return {}


def _save(data: dict) -> None:
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    _PREFS_FILE.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def get_regions() -> list[str]:
    return _load().get("regions", settings.region_list)


def set_regions(regions: list[str]) -> None:
    data = _load()
    data["regions"] = regions
    _save(data)


def get_keywords() -> list[str]:
    return _load().get("keywords", settings.keyword_list)


def set_keywords(keywords: list[str]) -> None:
    data = _load()
    data["keywords"] = keywords
    _save(data)
