"""Чистые экстракторы контактов из текста — без I/O, без side-effects.

Все regex скомпилированы один раз при импорте.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse

# ---------------------------------------------------------------------------
# Email
# ---------------------------------------------------------------------------
EMAIL_RE = re.compile(
    r"[a-zA-Z0-9._%+\-]{1,64}@[a-zA-Z0-9.\-]{1,253}\.[a-zA-Z]{2,10}",
    re.ASCII,
)

_IMG_EXT_RE = re.compile(r"\.(png|jpg|jpeg|gif|svg|webp)$", re.IGNORECASE)
_BAD_EMAIL_DOMAINS = frozenset({"example.com", "sentry.io", "wixpress.com"})
_BAD_EMAIL_TOKENS = re.compile(r"@2x|@3x", re.IGNORECASE)


def extract_emails(text: str) -> list[str]:
    """Возвращает уникальные email из текста (lowercase, без мусора)."""
    seen: dict[str, None] = {}
    for m in EMAIL_RE.finditer(text):
        addr = m.group(0).lower()
        local, domain = addr.rsplit("@", 1)
        if _IMG_EXT_RE.search(local):
            continue
        if _BAD_EMAIL_TOKENS.search(addr):
            continue
        if domain in _BAD_EMAIL_DOMAINS:
            continue
        seen.setdefault(addr, None)
    return list(seen)


# ---------------------------------------------------------------------------
# Phone
# ---------------------------------------------------------------------------
# Захватываем последовательности цифр/скобок/тире/пробелов после +7 или 8
_RAW_PHONE_RE = re.compile(
    r"(?<!\d)"            # не предшествует цифра
    r"(\+7|8)"            # префикс
    r"[\s\-\(]*"          # разделители
    r"(\d[\d\s\-\(\)]{6,17}\d)"  # тело номера (не жадное)
    r"(?!\d)",            # не следует цифра
)


def _clean_phone_digits(raw: str) -> str | None:
    """Оставляет только цифры и проверяет длину (11 цифр с ведущей 7)."""
    digits = re.sub(r"\D", "", raw)
    if len(digits) != 11:
        return None
    if digits[0] not in ("7", "8"):
        return None
    body = digits[1:]  # 10-значный номер без префикса
    # Тело из одной повторяющейся цифры — мусор (0000000000, 5555555555…)
    if len(set(body)) == 1:
        return None
    return "+7" + body


def extract_phones(text: str) -> list[str]:
    """Нормализует российские телефоны к +7XXXXXXXXXX, дедупликация."""
    seen: dict[str, None] = {}
    for m in _RAW_PHONE_RE.finditer(text):
        prefix, body = m.group(1), m.group(2)
        normalized = _clean_phone_digits(prefix + body)
        if normalized:
            seen.setdefault(normalized, None)
    return list(seen)


# ---------------------------------------------------------------------------
# Telegram
# ---------------------------------------------------------------------------
_TG_LINK_RE = re.compile(
    r"t\.me/([A-Za-z0-9_]{5,32})",
    re.IGNORECASE,
)
# @handle — не предшествует слово-символ или /
_TG_AT_RE = re.compile(
    r"(?<![/\w])@([A-Za-z0-9_]{5,32})",
)
_TG_EXCLUDED = frozenset({"channel", "username", "joinchat", "share", "addstickers"})


def extract_telegram(text: str) -> list[str]:
    seen: dict[str, None] = {}
    for m in _TG_LINK_RE.finditer(text):
        handle = m.group(1).lower()
        if handle not in _TG_EXCLUDED:
            seen.setdefault(f"@{handle}", None)
    for m in _TG_AT_RE.finditer(text):
        handle = m.group(1).lower()
        if handle not in _TG_EXCLUDED:
            seen.setdefault(f"@{handle}", None)
    return list(seen)


# ---------------------------------------------------------------------------
# VK
# ---------------------------------------------------------------------------
_VK_RE = re.compile(
    r"vk\.com/([A-Za-z0-9_.\-]{1,64})",
    re.IGNORECASE,
)
_VK_EXCLUDED = frozenset({"share", "widget", "app", "login", "id"})


def extract_vk(text: str) -> list[str]:
    seen: dict[str, None] = {}
    for m in _VK_RE.finditer(text):
        path = m.group(1).rstrip("/").lower()
        if path and path not in _VK_EXCLUDED:
            seen.setdefault(f"https://vk.com/{path}", None)
    return list(seen)


# ---------------------------------------------------------------------------
# WhatsApp
# ---------------------------------------------------------------------------
_WA_ME_RE = re.compile(r"wa\.me/(\d{7,15})", re.IGNORECASE)
_WA_API_RE = re.compile(
    r"api\.whatsapp\.com/send[^\"'>\s]*[?&]phone=(\d{7,15})",
    re.IGNORECASE,
)


def extract_whatsapp(text: str) -> list[str]:
    seen: dict[str, None] = {}
    for pattern in (_WA_ME_RE, _WA_API_RE):
        for m in pattern.finditer(text):
            num = m.group(1)
            seen.setdefault(f"+{num}", None)
    return list(seen)


# ---------------------------------------------------------------------------
# MAX мессенджер
# ---------------------------------------------------------------------------
_MAX_RE = re.compile(r"max\.ru/([A-Za-z0-9_.\-]{1,64})", re.IGNORECASE)


def extract_max(text: str) -> list[str]:
    seen: dict[str, None] = {}
    for m in _MAX_RE.finditer(text):
        path = m.group(1).rstrip("/")
        if path:
            seen.setdefault(f"https://max.ru/{path}", None)
    return list(seen)


# ---------------------------------------------------------------------------
# ИНН
# ---------------------------------------------------------------------------
_INN_RE = re.compile(r"(?<!\d)(\d{10}|\d{12})(?!\d)")


def _inn_valid(digits: str) -> bool:
    """Простая проверка: длина 10 или 12, не все одинаковые."""
    return len(set(digits)) > 1


def extract_inn(text: str) -> list[str]:
    seen: dict[str, None] = {}
    for m in _INN_RE.finditer(text):
        d = m.group(1)
        if _inn_valid(d):
            seen.setdefault(d, None)
    return list(seen)


# ---------------------------------------------------------------------------
# ОГРН
# ---------------------------------------------------------------------------
_OGRN_RE = re.compile(r"(?<!\d)(\d{13}|\d{15})(?!\d)")


def extract_ogrn(text: str) -> list[str]:
    seen: dict[str, None] = {}
    for m in _OGRN_RE.finditer(text):
        d = m.group(1)
        if len(set(d)) > 1:
            seen.setdefault(d, None)
    return list(seen)
