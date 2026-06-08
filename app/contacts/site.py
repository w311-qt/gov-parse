"""Парсинг сайтов компаний для извлечения контактов."""
from __future__ import annotations

import time
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from app.contacts.extractors import (
    extract_emails,
    extract_phones,
    extract_telegram,
    extract_vk,
    extract_whatsapp,
    extract_max,
)
from app.logging_conf import get_logger

logger = get_logger(__name__)

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
_MAX_BODY = 2 * 1024 * 1024  # 2 MB

# Ключевые слова для страниц с контактами
_CONTACT_KEYWORDS = (
    "contact", "kontakt", "контакт", "реквизит",
    "о компании", "about", "связаться", "feedback",
)


def fetch_html(url: str, timeout: float) -> str | None:
    """GET url → HTML-текст или None при ошибке / не-HTML / слишком большой."""
    try:
        with httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": _USER_AGENT},
        ) as client:
            resp = client.get(url)
        ct = resp.headers.get("content-type", "")
        if "html" not in ct.lower():
            logger.debug("fetch_html: не HTML (%s) для %s", ct, url)
            return None
        if len(resp.content) > _MAX_BODY:
            logger.debug("fetch_html: тело слишком большое (%d) для %s", len(resp.content), url)
            return None
        return resp.text
    except Exception as exc:
        logger.warning("fetch_html(%s): %s", url, exc)
        return None


def _same_domain(base: str, url: str) -> bool:
    return urlparse(base).netloc == urlparse(url).netloc


def find_contact_pages(base_url: str, html: str) -> list[str]:
    """Находит ссылки на страницы с контактами на том же домене (до 3 шт.)."""
    soup = BeautifulSoup(html, "lxml")
    seen: dict[str, None] = {}
    for a in soup.find_all("a", href=True):
        href: str = a["href"].strip()
        text: str = a.get_text(strip=True).lower()
        combined = (href + " " + text).lower()
        if any(kw in combined for kw in _CONTACT_KEYWORDS):
            abs_url = urljoin(base_url, href)
            parsed = urlparse(abs_url)
            if parsed.scheme in ("http", "https") and _same_domain(base_url, abs_url):
                seen.setdefault(abs_url, None)
                if len(seen) >= 3:
                    break
    return list(seen)


def _merge_lists(*lists: list) -> list:
    seen: dict = {}
    for lst in lists:
        for item in lst:
            seen.setdefault(item, None)
    return list(seen)


def parse_contacts_from_html(html: str) -> dict:
    """Извлекает все контакты из HTML: email/phone/socials/form."""
    soup = BeautifulSoup(html, "lxml")

    # Собираем mailto: и tel: из href атрибутов
    extra_text_parts: list[str] = []
    for a in soup.find_all("a", href=True):
        href: str = a["href"]
        extra_text_parts.append(href)

    # Видимый текст страницы
    visible_text = soup.get_text(separator=" ")
    full_text = visible_text + " " + " ".join(extra_text_parts)

    emails = extract_emails(full_text)
    phones = extract_phones(full_text)
    telegram = extract_telegram(full_text)
    vk = extract_vk(full_text)
    whatsapp = extract_whatsapp(full_text)
    max_links = extract_max(full_text)

    # Форма обратной связи: <form> с input/textarea типа message/email/text
    has_feedback_form = False
    for form in soup.find_all("form"):
        inputs = form.find_all(["input", "textarea"])
        for inp in inputs:
            name = (inp.get("name") or inp.get("placeholder") or inp.get("type") or "").lower()
            if any(kw in name for kw in ("message", "email", "text", "comment", "body", "mail")):
                has_feedback_form = True
                break
        if has_feedback_form:
            break

    return {
        "emails": emails,
        "phones": phones,
        "telegram": telegram,
        "vk": vk,
        "whatsapp": whatsapp,
        "max": max_links,
        "has_feedback_form": has_feedback_form,
    }


def _empty_contacts() -> dict:
    return {"emails": [], "phones": [], "telegram": [], "vk": [],
            "whatsapp": [], "max": [], "has_feedback_form": False}


def scrape_site(url: str, timeout: float, budget_deadline: float | None = None) -> dict:
    """Скрапит главную + до 2 контактных страниц, возвращает объединённые контакты."""
    result = _empty_contacts()

    def _time_left() -> float:
        if budget_deadline is None:
            return timeout
        return max(0.0, budget_deadline - time.monotonic())

    # Главная страница
    tl = _time_left()
    if tl <= 0:
        return result
    home_html = fetch_html(url, min(timeout, tl))
    if not home_html:
        return result

    home_contacts = parse_contacts_from_html(home_html)
    for key in ("emails", "phones", "telegram", "vk", "whatsapp", "max"):
        result[key] = _merge_lists(result[key], home_contacts[key])
    result["has_feedback_form"] = result["has_feedback_form"] or home_contacts["has_feedback_form"]

    # Контактные страницы (до 2)
    contact_urls = find_contact_pages(url, home_html)[:2]
    for cu in contact_urls:
        tl = _time_left()
        if tl <= 0:
            break
        chtml = fetch_html(cu, min(timeout, tl))
        if not chtml:
            continue
        cc = parse_contacts_from_html(chtml)
        for key in ("emails", "phones", "telegram", "vk", "whatsapp", "max"):
            result[key] = _merge_lists(result[key], cc[key])
        result["has_feedback_form"] = result["has_feedback_form"] or cc["has_feedback_form"]

    return result
