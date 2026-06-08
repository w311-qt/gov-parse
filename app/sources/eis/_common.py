"""Общие вспомогательные функции для парсеров ЕИС.

Используются parse_contract.py и parse_notice.py.
"""
from __future__ import annotations

import re
from datetime import datetime

from bs4 import BeautifulSoup, Tag

# ---------------------------------------------------------------------------
# Константы и регэкспы
# ---------------------------------------------------------------------------

_RU_MONTHS = {
    "январ": "01", "феврал": "02", "март": "03", "апрел": "04",
    "май": "05", "мая": "05", "июн": "06", "июл": "07",
    "август": "08", "сентябр": "09", "октябр": "10", "ноябр": "11", "декабр": "12",
}

_DATE_RE = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})")
_DATE_TIME_RE = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})\s+(\d{2}):(\d{2})")


# ---------------------------------------------------------------------------
# Функции парсинга
# ---------------------------------------------------------------------------

def _parse_date(s: str | None) -> str | None:
    """Возвращает строку dd.mm.yyyy из текста (только дата)."""
    if not s:
        return None
    m = _DATE_RE.search(s)
    return f"{m.group(1)}.{m.group(2)}.{m.group(3)}" if m else None


def _parse_datetime(s: str | None) -> datetime | None:
    """Парсит 'dd.mm.yyyy hh:mm ...' → datetime (наивный)."""
    if not s:
        return None
    m = _DATE_TIME_RE.search(s)
    if m:
        try:
            return datetime(
                int(m.group(3)), int(m.group(2)), int(m.group(1)),
                int(m.group(4)), int(m.group(5)),
            )
        except ValueError:
            pass
    # Только дата
    dm = _DATE_RE.search(s)
    if dm:
        try:
            return datetime(int(dm.group(3)), int(dm.group(2)), int(dm.group(1)))
        except ValueError:
            pass
    return None


def _clean(tag: Tag | None) -> str | None:
    """Извлекает чистый текст из тега; None если пусто."""
    if tag is None:
        return None
    t = tag.get_text(" ", strip=True)
    t = re.sub(r"\s+", " ", t).strip()
    return t or None


# ---------------------------------------------------------------------------
# Сбор пар (label, value) из .section__title / .section__info
# ---------------------------------------------------------------------------

def _collect_pairs(soup: BeautifulSoup) -> list[tuple[str, str]]:
    """
    Собирает все пары (label, value) из section__title / section__info в документе.
    Порядок сохраняется; ищет первый .section__info в том же <section> / родителе.
    """
    pairs: list[tuple[str, str]] = []
    for title_tag in soup.find_all(class_="section__title"):
        label = _clean(title_tag)
        if not label:
            continue
        # Ищем section__info: сначала в родителе title_tag (section), потом ниже
        parent = title_tag.parent
        info_tag = parent.find(class_="section__info") if parent else None
        if info_tag is None:
            continue
        value = _clean(info_tag)
        if value:
            pairs.append((label, value))
    return pairs


def _find_value(pairs: list[tuple[str, str]], *substrings: str) -> str | None:
    """
    Возвращает первое value, чей label содержит любую из подстрок (case-insensitive).
    """
    for label, value in pairs:
        l_low = label.lower()
        for sub in substrings:
            if sub.lower() in l_low:
                return value
    return None


def _find_value_index(pairs: list[tuple[str, str]], *substrings: str) -> int:
    """Возвращает индекс первой пары, чей label содержит любую из подстрок."""
    for i, (label, _) in enumerate(pairs):
        l_low = label.lower()
        for sub in substrings:
            if sub.lower() in l_low:
                return i
    return -1
