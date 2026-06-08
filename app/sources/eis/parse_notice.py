"""Парсер извещений (объявлений о закупках) ЕИС.

Работает офлайн — принимает сырой HTML-текст.
Извещение — новая закупка без поставщика/победителя.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime

from bs4 import BeautifulSoup

from app.contacts.extractors import extract_emails, extract_phones
from app.services.normalize import normalize_budget
from app.sources.base import RawTender
from app.sources.eis._common import (
    _collect_pairs, _find_value, _parse_datetime, _clean,
)

logger = logging.getLogger(__name__)

# Регэксп для ссылки на извещение: /notice/<type>/view/common-info.html?regNumber=<19 digits>
_NOTICE_HREF_RE = re.compile(
    r"/notice/(\w+)/view/common-info\.html\?regNumber=(\d{19})"
)

# Регэксп для номера извещения в HTML страницы карточки
_REG_NUMBER_RE = re.compile(r"regNumber=(\d{19})")

# Регэксп закона: «44-ФЗ», «223-ФЗ»
_LAW_RE = re.compile(r"(\d{2,3})-ФЗ")

# Нормализация телефона «7 9XXXXXXXXX» → «+79XXXXXXXXX»
_PHONE_NORM_RE = re.compile(r"(?<!\d)7\s+(\d{10})(?!\d)")


# ---------------------------------------------------------------------------
# Dataclasses
# ---------------------------------------------------------------------------

@dataclass
class SearchHit:
    """Краткая запись из списка результатов поиска."""
    notice_type: str
    reg_number: str
    law: str | None = None
    title: str | None = None
    customer: str | None = None
    budget: float | None = None


@dataclass
class ParsedNotice:
    """Разобранные данные карточки извещения."""
    notice_number: str
    notice_type: str | None = None
    law: str | None = None
    title: str | None = None
    customer: str | None = None
    customer_inn: str | None = None  # best-effort, обычно None для извещений
    region: str | None = None
    budget: float | None = None
    procurement_method: str | None = None
    publish_date: datetime | None = None
    deadline: datetime | None = None
    customer_phone: str | None = None
    customer_email: str | None = None


# ---------------------------------------------------------------------------
# Парсинг списка результатов поиска
# ---------------------------------------------------------------------------

def parse_search_results(html: str) -> list[SearchHit]:
    """
    Парсит HTML страницы результатов поиска ЕИС.
    Возвращает список SearchHit (по одному на карточку с корректной ссылкой на извещение).
    Пропускает карточки без ссылки на извещение.
    """
    soup = BeautifulSoup(html, "lxml")
    cards = soup.find_all(class_="search-registry-entry-block")
    hits: list[SearchHit] = []

    for card in cards:
        # Ищем ссылку на извещение
        notice_type: str | None = None
        reg_number: str | None = None
        for a in card.find_all("a", href=True):
            m = _NOTICE_HREF_RE.search(a["href"])
            if m:
                notice_type = m.group(1)
                reg_number = m.group(2)
                break

        if not notice_type or not reg_number:
            logger.debug("parse_search_results: карточка без ссылки на извещение — пропуск")
            continue

        # Закон
        card_text = card.get_text()
        law_m = _LAW_RE.search(card_text)
        law = law_m.group(1) if law_m else None

        # Наименование объекта закупки
        title_tag = card.find(class_="registry-entry__body-value")
        title = _clean(title_tag)

        # Заказчик
        cust_tag = card.find(class_="registry-entry__body-href")
        customer = _clean(cust_tag)

        # Цена
        price_tag = card.find(class_="price-block__value")
        price_raw = _clean(price_tag)
        # normalize_budget умеет обрабатывать '\xa0' и символ рубля
        if price_raw:
            # Убираем символ рубля и пробелы перед normalize_budget
            price_raw_clean = re.sub(r"[₽\s ]", "", price_raw).replace(",", ".")
            try:
                budget = float(price_raw_clean) if price_raw_clean else None
            except ValueError:
                budget = normalize_budget(price_raw)
        else:
            budget = None

        hits.append(SearchHit(
            notice_type=notice_type,
            reg_number=reg_number,
            law=law,
            title=title,
            customer=customer,
            budget=budget,
        ))

    return hits


# ---------------------------------------------------------------------------
# Парсинг карточки извещения
# ---------------------------------------------------------------------------

def parse_notice_card(
    html: str,
    source_url: str | None = None,
    notice_number: str | None = None,
    notice_type: str | None = None,
    law: str | None = None,
) -> ParsedNotice:
    """
    Парсит HTML карточки извещения ЕИС → ParsedNotice.
    Никогда не бросает исключение на отсутствующих полях — логирует предупреждение.

    Если notice_number не передан, пытается извлечь из HTML.
    """
    soup = BeautifulSoup(html, "lxml")
    pairs = _collect_pairs(soup)

    # --- Номер извещения ---
    if not notice_number:
        reg_m = _REG_NUMBER_RE.search(html)
        if reg_m:
            notice_number = reg_m.group(1)
        else:
            logger.warning("parse_notice_card: не найден regNumber в HTML")
            notice_number = "UNKNOWN"

    # --- Наименование объекта закупки ---
    title = _find_value(pairs, "Наименование объекта закупки")

    # --- Заказчик ---
    customer = _find_value(pairs, "Организация, осуществляющая размещение")
    # Поле может начинаться с «Заказчик <название>», убираем префикс
    if customer and customer.startswith("Заказчик "):
        customer = customer[len("Заказчик "):].strip() or customer

    # --- Регион (прямое поле, без эвристики) ---
    region = _find_value(pairs, "Регион")

    # --- Бюджет (НМЦК). Метка зависит от типа извещения:
    #   ea20/zk20 (живые) — «Начальная (максимальная) цена контракта»;
    #   часть карточек — «Максимальное значение цены контракта». ---
    budget_raw = _find_value(
        pairs,
        "Начальная (максимальная) цена контракта",
        "Максимальное значение цены контракта",
    )
    budget = normalize_budget(budget_raw)

    # --- Дата начала подачи заявок (дата публикации) ---
    publish_date_raw = _find_value(pairs, "Дата и время начала срока подачи заявок")
    publish_date = _parse_datetime(publish_date_raw)

    # --- Дедлайн подачи заявок ---
    deadline_raw = _find_value(pairs, "Дата и время окончания срока подачи заявок")
    deadline = _parse_datetime(deadline_raw)

    # --- Способ определения поставщика ---
    procurement_method = _find_value(
        pairs, "Способ определения поставщика"
    )

    # --- Контактный email ---
    email_raw = _find_value(pairs, "Адрес электронной почты")
    customer_email: str | None = None
    if email_raw:
        emails = extract_emails(email_raw)
        customer_email = emails[0] if emails else email_raw.strip() or None

    # --- Контактный телефон ---
    phone_raw = _find_value(pairs, "Номер контактного телефона")
    customer_phone: str | None = None
    if phone_raw:
        # Нормализуем «7 9XXXXXXXXX» → «+79XXXXXXXXX» перед передачей в extractor
        normalized = _PHONE_NORM_RE.sub(r"+7\1", phone_raw)
        # Формат «7-499-6122938»: заменяем ведущую «7» (без +) на «+7»
        # _RAW_PHONE_RE требует «+7» или «8» в начале
        normalized = re.sub(r"^7(?=[\-\s(])", "+7", normalized)
        phones = extract_phones(normalized)
        customer_phone = phones[0] if phones else phone_raw.strip() or None

    return ParsedNotice(
        notice_number=notice_number,
        notice_type=notice_type,
        law=law,
        title=title,
        customer=customer,
        region=region,
        budget=budget,
        procurement_method=procurement_method,
        publish_date=publish_date,
        deadline=deadline,
        customer_phone=customer_phone,
        customer_email=customer_email,
    )


# ---------------------------------------------------------------------------
# Конвертация в RawTender
# ---------------------------------------------------------------------------

def to_raw_tender(pn: ParsedNotice, source_url: str | None = None) -> RawTender:
    """Отображает ParsedNotice → RawTender для передачи в MonitoringService."""
    companies: list[dict] = []
    if pn.customer and (pn.customer_phone or pn.customer_email):
        contacts: list[dict] = []
        if pn.customer_phone:
            contacts.append({"type": "phone", "value": pn.customer_phone, "source": "eis_notice_customer"})
        if pn.customer_email:
            contacts.append({"type": "email", "value": pn.customer_email, "source": "eis_notice_customer"})
        companies.append({
            "name": pn.customer,
            "inn": pn.customer_inn,
            "role": "заказчик",
            "contacts": contacts,
        })
    return RawTender(
        tender_number=pn.notice_number,
        title=pn.title or pn.notice_number,
        description=None,
        region=pn.region,
        customer=pn.customer,
        budget=pn.budget,
        status="Подача заявок",
        publish_date=pn.publish_date,
        law=pn.law,
        source_url=source_url,
        companies=companies,
        winners=[],
        participants=[],
    )
