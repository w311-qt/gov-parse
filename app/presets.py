"""Готовые наборы фильтров («пресеты»), которые пользователь добавляет в один тап.

Пресет — это обычный набор prefs со всеми полями, включая опциональные:
    keywords      — ОБЯЗАТЕЛЬНОЕ условие (фильтр): материал должен встретиться;
    search_terms  — виды работ, расширяют поиск по ЕИС, но НЕ фильтруют;
    days / year   — окно по дате публикации.
"""
from __future__ import annotations

from app import prefs

# Материалы — обязательное условие (OR + стемминг в фильтре).
_BLAGOUSTROYSTVO_MATERIALS = [
    "бордюр",
    "бортовой камень",
    "тротуарная плитка",
    "бетонная плитка",
    "6к7",
    "брусчатка",
]

# Виды работ, где встречается материал — только для расширения охвата поиска ЕИС.
_BLAGOUSTROYSTVO_WORKS = [
    "благоустройство",
    "тротуар",
    "поставка",
    "строительство дороги",
    "ремонт дороги",
]

PRESETS: list[dict] = [
    {
        "key": "blago2026",
        "name": "🧱 Благоустройство/дороги 2026",
        "regions": [],
        "keywords": _BLAGOUSTROYSTVO_MATERIALS,
        "search_terms": _BLAGOUSTROYSTVO_WORKS,
        "law": None,
        "days": 10,
        "year": 2026,
    },
]


def get_preset(key: str) -> dict | None:
    """Пресет по ключу или None."""
    for p in PRESETS:
        if p["key"] == key:
            return p
    return None


def apply_preset(user_id: int, key: str) -> dict | None:
    """Добавляет пресет как новый набор пользователю. Возвращает пресет или None."""
    preset = get_preset(key)
    if preset is None:
        return None
    prefs.add_profile(
        user_id,
        name=preset["name"],
        regions=preset.get("regions"),
        keywords=preset.get("keywords"),
        law=preset.get("law"),
        search_terms=preset.get("search_terms"),
        days=preset.get("days"),
        year=preset.get("year"),
    )
    return preset
