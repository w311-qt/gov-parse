"""Парсер карточки контракта ЕИС (zakupki.gov.ru).

Работает офлайн — принимает сырой HTML-текст.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from bs4 import BeautifulSoup, Tag

from app.contacts.extractors import extract_emails, extract_phones
from app.services.normalize import normalize_inn, normalize_budget
from app.sources.base import RawTender
from app.sources.eis._common import (
    _RU_MONTHS, _DATE_RE, _DATE_TIME_RE,
    _parse_date, _parse_datetime, _clean,
    _collect_pairs, _find_value, _find_value_index,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Dataclass результата парсинга
# ---------------------------------------------------------------------------

@dataclass
class ParsedContract:
    reestr_number: str
    notice_number: str | None = None
    status: str | None = None
    subject: str | None = None
    price: float | None = None
    currency: str | None = None
    customer_name: str | None = None
    customer_inn: str | None = None
    place_of_delivery: str | None = None
    region: str | None = None
    law: str | None = None
    publish_date: datetime | None = None
    conclusion_date: str | None = None
    exec_start: str | None = None
    exec_end: str | None = None
    # Поставщик
    supplier_name: str | None = None
    supplier_inn: str | None = None
    supplier_is_ip: bool = False
    supplier_address: str | None = None
    supplier_phone: str | None = None
    supplier_email: str | None = None


# ---------------------------------------------------------------------------
# Определение региона из строки места поставки
# ---------------------------------------------------------------------------

# Порядок важен: более специфичные — раньше
_REGION_PATTERNS: list[tuple[re.Pattern, str]] = [
    # Города федерального значения
    (re.compile(r"г\.?\s*Москва|город\s+Москва", re.I), "Москва"),
    (re.compile(r"г\.?\s*Санкт.Петербург|город\s+Санкт.Петербург", re.I), "Санкт-Петербург"),
    (re.compile(r"г\.?\s*Севастополь|город\s+Севастополь", re.I), "Севастополь"),
    # Автономные округа (до «области», чтобы не захватить подстроку «область»)
    (re.compile(r"Ямало.Ненецкий\s+автономный\s+округ|а\.окр\.\s*Ямало.Ненецкий|Ямало-Ненецкий\s+а\.окр", re.I),
     "Ямало-Ненецкий автономный округ"),
    (re.compile(r"Ханты.Мансийский\s+автономный\s+округ|ХМАО", re.I), "Ханты-Мансийский автономный округ"),
    (re.compile(r"Ненецкий\s+автономный\s+округ", re.I), "Ненецкий автономный округ"),
    (re.compile(r"Чукотский\s+автономный\s+округ", re.I), "Чукотский автономный округ"),
    # Прочие АО
    (re.compile(r"(\w+(?:-\w+)?)\s+автономный\s+округ", re.I), None),  # None → взять из match
    # Республики
    (re.compile(r"Республика\s+([\w\s\-]+?)(?:,|$)", re.I), None),
    (re.compile(r"([\w\s\-]+?)\s+Республика(?:,|$)", re.I), None),
    # Края
    (re.compile(r"([\w\-]+(?:\s+[\w\-]+)?)\s+край(?:,|$)", re.I), None),
    # Области
    (re.compile(r"([\w\-]+(?:\s+[\w\-]+)?)\s+область(?:,|$)", re.I), None),
]


def _derive_region(place: str | None) -> str | None:
    """Пытается извлечь субъект РФ из строки места поставки."""
    if not place:
        return None
    for pattern, fixed in _REGION_PATTERNS:
        m = pattern.search(place)
        if m:
            if fixed:
                return fixed
            # Берём первую группу захвата
            try:
                candidate = m.group(1).strip(" ,.")
                return candidate if candidate else None
            except IndexError:
                return m.group(0).strip(" ,.")
    return None


# ---------------------------------------------------------------------------
# Определение закона из текста страницы
# ---------------------------------------------------------------------------

def _detect_law(soup: BeautifulSoup) -> str:
    """
    Возвращает '44' или '223'.

    Стратегия: смотрим на URL-пути в теге <script> (contextPath) и <title>.
    Навигационное меню содержит оба закона — игнорируем его.
    Карточки контрактов 223-ФЗ живут по пути /epz/contractfz223/;
    карточки 44-ФЗ — по /epz/contract/.
    Default — '44'.
    """
    # contextPath = "/epz/contract" or "/epz/contractfz223"
    script_texts = [t.get_text() for t in soup.find_all("script") if t.string]
    for st in script_texts:
        if "contractfz223" in st.lower():
            return "223"
        if "/epz/contract" in st.lower():
            return "44"
    # Fallback: заголовок страницы
    title = soup.find("title")
    if title and "223" in title.get_text():
        return "223"
    return "44"


# ---------------------------------------------------------------------------
# Парсинг таблицы поставщиков
# ---------------------------------------------------------------------------

def _parse_supplier_table(soup: BeautifulSoup) -> dict[str, Any]:
    """
    Ищет таблицу blockInfo__table с заголовком 'Организация' и ячейкой 'ИНН:'.
    Разбирает первую строку данных → dict.
    TODO: поддержка нескольких поставщиков (взять только первого — текущее поведение).
    """
    result: dict[str, Any] = {}

    # Находим все blockInfo__table
    for table in soup.find_all("table", class_=re.compile(r"blockInfo__table")):
        header_text = table.get_text(" ").lower()
        if "организация" not in header_text or "инн:" not in table.get_text(" ").lower():
            continue

        # Нашли нужную таблицу — берём первую строку данных
        rows = table.find_all("tr")
        data_row: Tag | None = None
        for row in rows:
            # Пропускаем заголовочные строки (th)
            if row.find("th"):
                continue
            cells = row.find_all("td")
            if cells:
                data_row = row
                break

        if data_row is None:
            continue

        cells = data_row.find_all("td")
        if not cells:
            continue

        # Колонка 0: организация + ИНН
        org_cell = cells[0]
        org_text = org_cell.get_text(" ", strip=True)
        org_text = re.sub(r"\s+", " ", org_text).strip()

        # Имя — первая строка до «Индивидуальный» или «ИНН:»
        name_match = re.split(r"\s*(?:Индивидуальный|ООО|ОАО|ЗАО|АО|ИНН:)", org_text)
        supplier_name = name_match[0].strip() if name_match else org_text

        # ИП?
        supplier_is_ip = bool(re.search(r"Индивидуальный\s*предприниматель", org_text, re.I))

        # ИНН из <span> рядом с «ИНН:»
        inn_span = org_cell.find("span", class_="grey-main-light")
        supplier_inn: str | None = None
        if inn_span:
            next_sib = inn_span.find_next_sibling("span")
            if next_sib:
                supplier_inn = normalize_inn(next_sib.get_text(strip=True))
        if not supplier_inn:
            # Резервный поиск паттерна «ИНН: <digits>»
            m = re.search(r"ИНН:\s*(\d{10,12})", org_text)
            if m:
                supplier_inn = normalize_inn(m.group(1))

        # Колонка 2: адрес нахождения (может сдвигаться если нет колонки «Страна»)
        # Ищем по содержимому — адрес обычно содержит почтовый индекс или «ул.»
        supplier_address: str | None = None
        # Ищем ячейки 2, 3 (адрес нахождения / почтовый адрес)
        for col_idx in range(1, min(4, len(cells))):
            cell_text = _clean(cells[col_idx])
            if cell_text and re.search(r"\d{6}|ул\.|г\.|пр\.", cell_text, re.I):
                supplier_address = cell_text
                break

        # Последняя непустая ячейка — телефон/email
        phone_text = ""
        email_text = ""
        for col_idx in range(len(cells) - 1, -1, -1):
            ct = _clean(cells[col_idx])
            if ct and ("@" in ct or re.search(r"[\d\-\(\)\+]", ct)):
                phone_text = ct
                email_text = ct
                break

        # Нормализуем «7 9XXXXXXXXX» → «+79XXXXXXXXX» перед передачей в extractor
        normalized_phone_text = re.sub(r"(?<!\d)7\s+(\d{10})(?!\d)", r"+7\1", phone_text)
        phones = extract_phones(normalized_phone_text) if phone_text else []
        emails = extract_emails(email_text) if email_text else []

        result = {
            "name": supplier_name or "",
            "inn": supplier_inn,
            "is_ip": supplier_is_ip,
            "address": supplier_address,
            "phone": phones[0] if phones else None,
            "email": emails[0] if emails else None,
        }
        break  # берём только первую найденную таблицу

    return result


# ---------------------------------------------------------------------------
# Главная функция парсинга
# ---------------------------------------------------------------------------

def parse_contract_card(html: str, source_url: str | None = None) -> ParsedContract:
    """
    Парсит HTML карточки контракта ЕИС → ParsedContract.
    Никогда не бросает исключение на отсутствующих полях — логирует предупреждение.
    """
    soup = BeautifulSoup(html, "lxml")

    pairs = _collect_pairs(soup)

    # --- Реестровый номер (обязательный) ---
    reestr_raw = _find_value(pairs, "Реестровый номер контракта")
    if not reestr_raw:
        logger.warning("parse_contract_card: не найден реестровый номер")
        reestr_raw = "UNKNOWN"
    reestr_number = re.sub(r"\s+", "", reestr_raw)

    # --- Номер извещения ---
    notice_raw = _find_value(pairs, "Номер извещения")
    notice_number = re.sub(r"\s+", "", notice_raw) if notice_raw else None

    # --- Статус ---
    status = _find_value(pairs, "Статус контракта")

    # --- Способ определения поставщика (для информации, не используем напрямую) ---

    # --- Дата размещения ---
    publish_date_raw = _find_value(pairs, "Дата размещения")
    publish_date = _parse_datetime(publish_date_raw)

    # --- Заказчик ---
    customer_name = _find_value(pairs, "Полное наименование заказчика")

    # ИНН заказчика: ищем первую пару с label == "ИНН" (без длинного префикса),
    # которая идёт ПОСЛЕ «Полное наименование заказчика» в списке пар.
    customer_inn: str | None = None
    cust_idx = _find_value_index(pairs, "Полное наименование заказчика")
    if cust_idx >= 0:
        for label, value in pairs[cust_idx:]:
            if label.strip().lower() == "инн":
                customer_inn = normalize_inn(value)
                break

    # --- Даты контракта ---
    conclusion_date = _parse_date(_find_value(pairs, "Дата заключения контракта"))
    exec_start = _parse_date(_find_value(pairs, "Дата начала исполнения"))
    exec_end = _parse_date(_find_value(pairs, "Дата окончания исполнения"))

    # --- Предмет, цена, валюта ---
    subject = _find_value(pairs, "Предмет контракта")
    price_raw = _find_value(pairs, "Цена контракта")
    price = normalize_budget(price_raw)

    currency_raw = _find_value(pairs, "Валюта контракта")
    currency = currency_raw

    # --- Место поставки / регион ---
    place_raw = _find_value(pairs, "Место поставки товара", "Место поставки")
    place_of_delivery = place_raw
    region = _derive_region(place_of_delivery)

    # --- Определение закона ---
    law = _detect_law(soup)

    # --- Поставщик ---
    sup = _parse_supplier_table(soup)

    return ParsedContract(
        reestr_number=reestr_number,
        notice_number=notice_number,
        status=status,
        subject=subject,
        price=price,
        currency=currency,
        customer_name=customer_name,
        customer_inn=customer_inn,
        place_of_delivery=place_of_delivery,
        region=region,
        law=law,
        publish_date=publish_date,
        conclusion_date=conclusion_date,
        exec_start=exec_start,
        exec_end=exec_end,
        supplier_name=sup.get("name"),
        supplier_inn=sup.get("inn"),
        supplier_is_ip=sup.get("is_ip", False),
        supplier_address=sup.get("address"),
        supplier_phone=sup.get("phone"),
        supplier_email=sup.get("email"),
    )


# ---------------------------------------------------------------------------
# Конвертация в RawTender
# ---------------------------------------------------------------------------

def parse_contract_search_results(html: str) -> list[str]:
    """
    Парсит HTML страницы результатов поиска реестра контрактов ЕИС.
    Возвращает упорядоченный список уникальных реестровых номеров (≥19 цифр).
    """
    _REESTR_RE = re.compile(r"reestrNumber=(\d{19,})")
    soup = BeautifulSoup(html, "lxml")
    seen: dict[str, None] = {}  # ordered set via dict
    cards = soup.find_all(class_="search-registry-entry-block")
    target = cards if cards else [soup]
    for node in target:
        node_html = str(node)
        for m in _REESTR_RE.finditer(node_html):
            seen[m.group(1)] = None
    return list(seen.keys())


def to_raw_tender(pc: ParsedContract, source_url: str | None = None) -> RawTender:
    """Отображает ParsedContract → RawTender для передачи в MonitoringService."""

    tender_number = pc.notice_number or pc.reestr_number

    # Контакты поставщика (phone/email)
    contacts: list[dict] = []
    if pc.supplier_phone:
        contacts.append({"type": "phone", "value": pc.supplier_phone})
    if pc.supplier_email:
        contacts.append({"type": "email", "value": pc.supplier_email})

    companies: list[dict] = []
    if pc.supplier_name or pc.supplier_inn:
        company: dict = {
            "name": pc.supplier_name or pc.supplier_inn or "",
            "inn": pc.supplier_inn,
            "address": pc.supplier_address,
        }
        if contacts:
            company["contacts"] = contacts
        companies.append(company)

    winners = [pc.supplier_inn] if pc.supplier_inn else []
    participants = list(winners)

    return RawTender(
        tender_number=tender_number,
        title=pc.subject or tender_number,
        description=None,
        region=pc.region,
        customer=pc.customer_name,
        budget=pc.price,
        status=pc.status,
        publish_date=pc.publish_date,
        law=pc.law,
        source_url=source_url,
        companies=companies,
        winners=winners,
        participants=participants,
    )
