"""Фильтрация тендеров по регионам и ключевым словам.

Особенности:
- Ключевые слова: OR-семантика (совпадение любого) + русский стемминг.
- Регионы: клиентская нормализация с таблицей алиасов.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from app.sources.base import RawTender

# ---------------------------------------------------------------------------
# Вспомогательные функции
# ---------------------------------------------------------------------------

_ENDINGS = (
    # длинные окончания — первыми
    "ого", "его", "ыми", "ими", "ому", "ему",
    "ая", "яя", "ое", "ее", "ой", "ый", "ий",
    "ом", "ем", "ах", "ях", "ов", "ев", "ам", "ям",
    "ью", "ье",
    "и", "ы", "а", "я", "у", "ю", "е", "о", "ь", "й",
)

_MIN_STEM = 3  # минимальная длина основы после усечения окончания

_NON_WORD_RE = re.compile(r"[^а-яёa-z0-9]+")


def _normalize(s: str) -> str:
    """Нижний регистр, ё→е, обрезка пробелов."""
    return s.lower().replace("ё", "е").strip()


def _stem(word: str) -> str:
    """Грубый инфлекционный стеммер для русских слов.

    Отсекает самое длинное подходящее окончание при условии, что
    остаток (основа) не короче _MIN_STEM символов.
    """
    w = _normalize(word)
    for ending in _ENDINGS:
        if w.endswith(ending) and len(w) - len(ending) >= _MIN_STEM:
            return w[: -len(ending)]
    return w


def _tokenize(text: str) -> list[str]:
    """Разбивает текст на токены (только буквы/цифры, нижний регистр)."""
    return [t for t in _NON_WORD_RE.split(text.lower()) if t]


# ---------------------------------------------------------------------------
# Карта алиасов регионов: нормализованный алиас → фрагмент строки ЕИС
# ---------------------------------------------------------------------------

_REGION_ALIASES: dict[str, str] = {
    # Москва
    "мск":                    "москва",
    "москва":                 "москва",
    # Санкт-Петербург
    "спб":                    "петербург",
    "питер":                  "петербург",
    "санкт-петербург":        "петербург",
    "петербург":              "петербург",
    # Севастополь
    "севастополь":            "севастополь",
    # Московская область
    "подмосковье":            "московск",
    "московская область":     "московск",
    # ЯНАО
    "янао":                   "ямало-ненец",
    "ямало-ненецкий":         "ямало-ненец",
    # ХМАО
    "хмао":                   "ханты-мансийск",
    "югра":                   "ханты-мансийск",
    "ханты-мансийский":       "ханты-мансийск",
    # Татарстан
    "татарстан":              "татарстан",
    # Башкортостан
    "башкирия":               "башкортостан",
    "башкортостан":           "башкортостан",
    # Саха (Якутия)
    "якутия":                 "якути",
    "саха":                   "якути",
    # Чувашия
    "чувашия":                "чуваш",
    # Удмуртия
    "удмуртия":               "удмурт",
}

_PAREN_RE = re.compile(r"[()]")


def _region_canon(user_term: str) -> str:
    """Приводит пользовательское название региона к каноническому фрагменту."""
    normalized = _normalize(user_term)
    if normalized in _REGION_ALIASES:
        return _REGION_ALIASES[normalized]
    # Убираем скобки, схлопываем пробелы
    cleaned = _PAREN_RE.sub("", normalized)
    return re.sub(r"\s+", " ", cleaned).strip()


def region_search_term(user_term: str) -> str:
    """Фрагмент региона для полнотекстового поиска ЕИС.

    Разворачивает алиас в каноническое имя (ЯНАО → «ямало-ненец»), чтобы поиск
    по строке «слово регион» подтягивал извещения нужного региона (повышает
    recall; точность всё равно держит клиентский region_matches при выдаче).
    """
    return _region_canon(user_term)


# ---------------------------------------------------------------------------
# Публичные функции сопоставления
# ---------------------------------------------------------------------------

def keyword_matches(text: str, keywords: list[str]) -> bool:
    """OR-матч ключевых слов со стеммингом.

    Пустой список → True (нет фильтра).
    Совпадение: стем токена равен стему ключевого слова (начало токена ≥ 3 символов).
    """
    if not keywords:
        return True

    kw_stems = [_stem(kw) for kw in keywords if kw.strip()]
    if not kw_stems:
        return True

    token_stems = [_stem(t) for t in _tokenize(text)]

    for ks in kw_stems:
        for ts in token_stems:
            if len(ks) >= _MIN_STEM:
                if ts == ks or ts.startswith(ks):
                    return True
            else:
                if ts == ks:
                    return True
    return False


def region_matches(region: str | None, regions: list[str]) -> bool:
    """Проверяет, входит ли регион ЕИС в список пользовательских регионов.

    Пустой список → True (нет фильтра).
    """
    if not regions:
        return True
    if not region:
        return False

    eis = _normalize(region)
    eis_clean = _PAREN_RE.sub("", eis)
    eis_clean = re.sub(r"\s+", " ", eis_clean).strip()

    for user_region in regions:
        frag = _region_canon(user_region)
        if frag in eis or frag in eis_clean:
            return True
    return False


def law_matches(raw_law: str | None, profile_law: str | None) -> bool:
    """Проверяет соответствие закона (44/223-ФЗ).

    Пустое значение профиля → True (нет ограничения по закону).
    """
    if not profile_law:
        return True
    return (raw_law or "").strip() == str(profile_law).strip()


def date_matches(
    publish_date: datetime | None,
    days: int | None = None,
    year: int | None = None,
    now: datetime | None = None,
) -> bool:
    """Проверяет попадание даты публикации в окно «последние N дней» и/или «год».

    Пустые days/year → True (нет ограничения по дате).
    Если ограничение задано, а publish_date нет — False: окно обязательное, а
    подтвердить его нечем (лучше не показать, чем показать вне диапазона).
    """
    if not days and not year:
        return True
    if publish_date is None:
        return False
    if year is not None and publish_date.year != year:
        return False
    if days:
        ref = now or datetime.now()
        if publish_date < ref - timedelta(days=days):
            return False
    return True


def _haystack(raw: RawTender) -> str:
    """Текст для поиска ключевых слов: заголовок + описание + заказчик."""
    return " ".join(filter(None, [raw.title, raw.description, raw.customer]))


def matches_filters(
    raw: RawTender,
    regions: list[str],
    keywords: list[str],
) -> bool:
    """Возвращает True если тендер проходит все активные фильтры (один набор).

    Пустой список фильтра = «пропустить всё».
    """
    if not region_matches(raw.region, regions):
        return False
    if not keyword_matches(_haystack(raw), keywords):
        return False
    return True


def profile_matches(raw: RawTender, profile: dict) -> bool:
    """True, если тендер удовлетворяет одному набору фильтров (AND внутри набора).

    Набор = {regions: [...], keywords: [...], law: "44"|"223"|None}.
    Пустые регионы/слова внутри набора означают «без ограничения» по этому полю.
    """
    if not region_matches(raw.region, profile.get("regions") or []):
        return False
    if not keyword_matches(_haystack(raw), profile.get("keywords") or []):
        return False
    if not law_matches(raw.law, profile.get("law")):
        return False
    if not date_matches(raw.publish_date, profile.get("days"), profile.get("year")):
        return False
    return True


def matches_profiles(raw: RawTender, profiles: list[dict]) -> bool:
    """True, если тендер совпал хотя бы с одним набором (OR между наборами).

    Пустой список наборов = «пропустить всё».
    """
    if not profiles:
        return True
    return any(profile_matches(raw, p) for p in profiles)
