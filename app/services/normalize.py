"""Нормализация полей тендеров — чистые функции, без БД."""
from __future__ import annotations

import re
from typing import Any

from app.sources.base import RawTender
from app.services.categorize import classify


def clean_text(s: str | None) -> str | None:
    """Убирает лишние пробелы; возвращает None для пустой строки."""
    if s is None:
        return None
    result = re.sub(r"\s+", " ", s).strip()
    return result or None


def normalize_region(s: str | None) -> str | None:
    """Чистит регион: убирает лишние пробелы, но сохраняет исходный регистр."""
    if s is None:
        return None
    s = re.sub(r"\s+", " ", s).strip()
    return s or None


def normalize_inn(s: str | None) -> str | None:
    """Оставляет только цифры; None если длина не 10 или 12."""
    if s is None:
        return None
    digits = re.sub(r"\D", "", s)
    return digits if len(digits) in (10, 12) else None


def normalize_law(s: str | None) -> str | None:
    """Извлекает '44' или '223' из строк вроде '44-ФЗ', '223'."""
    if s is None:
        return None
    m = re.search(r"\b(44|223)\b", s)
    return m.group(1) if m else None


def normalize_budget(v: Any) -> float | None:
    """Принимает float/int/str ('4 850 000,00'); возвращает float или None."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    # строка: убираем пробелы и неразрывные пробелы, заменяем запятую на точку
    s = str(v).replace(" ", "").replace(" ", "").replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def normalized_fields(raw: RawTender) -> dict:
    """Возвращает словарь полей тендера, готовый к присвоению модели Tender."""
    category = raw.category or classify(raw.title, raw.description)
    return {
        "tender_number": raw.tender_number,
        "title": clean_text(raw.title) or raw.tender_number,
        "description": clean_text(raw.description),
        "region": normalize_region(raw.region),
        "customer": clean_text(raw.customer),
        "budget": normalize_budget(raw.budget),
        "status": raw.status or "active",
        "publish_date": raw.publish_date,
        "law": normalize_law(raw.law),
        "source_url": raw.source_url,
        "category": clean_text(category),
    }
