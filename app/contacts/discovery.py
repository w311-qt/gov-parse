"""Сервис обнаружения контактов компании (4 уровня)."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.config import settings
from app.contacts.dadata import DaData
from app.contacts.site import scrape_site
from app.db.models import Company, Contact
from app.db.session import get_session
from app.logging_conf import get_logger
from app.services.companies import upsert_company

logger = get_logger(__name__)

# Уровни доверия к источникам
CONFIDENCE: dict[str, float] = {
    "dadata_person": 0.9,
    "dadata": 0.85,
    "site_email": 0.7,
    "site_phone": 0.7,
    "social": 0.6,
    "feedback_form": 0.5,
    "search": 0.4,
}


@dataclass
class DiscoveryResult:
    company_id: int
    found: int = 0                          # новых контактов сохранено
    by_type: dict[str, int] = field(default_factory=dict)


class ContactDiscoveryService:
    def __init__(self, dadata: DaData | None = None) -> None:
        self._dadata = dadata or DaData()

    # ------------------------------------------------------------------
    # Вспомогательный метод: сохранить контакт без дубля
    # ------------------------------------------------------------------
    def _save_contact(
        self,
        session: Session,
        result: DiscoveryResult,
        *,
        company_id: int,
        type_: str,
        value: str,
        source: str,
        confidence: float,
        role: str | None = None,
    ) -> None:
        value = value.strip()
        if not value:
            return
        # Проверяем дубль по (company_id, type, value)
        exists = (
            session.query(Contact)
            .filter(
                Contact.company_id == company_id,
                Contact.type == type_,
                Contact.value == value,
            )
            .first()
        )
        if exists:
            return
        contact = Contact(
            company_id=company_id,
            type=type_,
            value=value,
            source=source,
            confidence_score=confidence,
            role=role,
        )
        session.add(contact)
        result.found += 1
        result.by_type[type_] = result.by_type.get(type_, 0) + 1

    def discover(self, session: Session, company: Company) -> DiscoveryResult:
        """Основной метод: запускает все уровни и возвращает DiscoveryResult."""
        result = DiscoveryResult(company_id=company.id)
        deadline = time.monotonic() + settings.contact_discovery_timeout_seconds

        # ==============================================================
        # L2 — DaData (официальные реестры)
        # ==============================================================
        try:
            if self._dadata.available() and company.inn:
                suggestion = self._dadata.find_by_inn(company.inn)
                if suggestion:
                    parsed = self._dadata.parse(suggestion)

                    # Обогащаем компанию отсутствующими полями
                    enrich: dict = {}
                    for field_name in ("name", "ogrn", "address"):
                        val = parsed.get(field_name, "")
                        if val and not getattr(company, field_name, None):
                            enrich[field_name] = val
                    if enrich:
                        enrich["inn"] = company.inn
                        upsert_company(session, enrich)

                    # Руководство → Contact(type="person")
                    for person in parsed.get("management") or []:
                        pname = person.get("name", "").strip()
                        if pname:
                            self._save_contact(
                                session, result,
                                company_id=company.id,
                                type_="person",
                                value=pname,
                                source="dadata",
                                confidence=CONFIDENCE["dadata_person"],
                                role=person.get("role") or person.get("post"),
                            )
            else:
                logger.debug("L2 DaData пропущен (нет токена или ИНН)")
        except Exception as exc:
            logger.error("L2 DaData ошибка для company_id=%d: %s", company.id, exc)

        # ==============================================================
        # L1 / L3 — Сайт компании
        # ==============================================================
        try:
            website = (company.website or "").strip()
            if website and time.monotonic() < deadline:
                site_data = scrape_site(website, settings.http_timeout_seconds, deadline)

                for email in site_data.get("emails") or []:
                    self._save_contact(session, result,
                                       company_id=company.id, type_="email",
                                       value=email, source="site",
                                       confidence=CONFIDENCE["site_email"])

                for phone in site_data.get("phones") or []:
                    self._save_contact(session, result,
                                       company_id=company.id, type_="phone",
                                       value=phone, source="site",
                                       confidence=CONFIDENCE["site_phone"])

                for tg in site_data.get("telegram") or []:
                    self._save_contact(session, result,
                                       company_id=company.id, type_="telegram",
                                       value=tg, source="site",
                                       confidence=CONFIDENCE["social"])

                for vk in site_data.get("vk") or []:
                    self._save_contact(session, result,
                                       company_id=company.id, type_="vk",
                                       value=vk, source="site",
                                       confidence=CONFIDENCE["social"])

                for wa in site_data.get("whatsapp") or []:
                    self._save_contact(session, result,
                                       company_id=company.id, type_="whatsapp",
                                       value=wa, source="site",
                                       confidence=CONFIDENCE["social"])

                for mx in site_data.get("max") or []:
                    self._save_contact(session, result,
                                       company_id=company.id, type_="max",
                                       value=mx, source="site",
                                       confidence=CONFIDENCE["social"])

                if site_data.get("has_feedback_form"):
                    self._save_contact(session, result,
                                       company_id=company.id, type_="feedback_form",
                                       value=website, source="site",
                                       confidence=CONFIDENCE["feedback_form"])
            else:
                if not website:
                    logger.debug("L1/L3 пропущен: нет website у company_id=%d", company.id)
                else:
                    logger.debug("L1/L3 пропущен: бюджет времени исчерпан")
        except Exception as exc:
            logger.error("L1/L3 ошибка для company_id=%d: %s", company.id, exc)

        # ==============================================================
        # L4 — Поисковые системы (STUB)
        # ==============================================================
        logger.info("L4 search skipped (no API key) для company_id=%d", company.id)
        # TODO: интеграция с Google Custom Search / SerpAPI когда появится ключ

        try:
            session.flush()
        except Exception as exc:
            logger.error("Ошибка flush при discover company_id=%d: %s", company.id, exc)

        logger.info(
            "discover company_id=%d: found=%d by_type=%s",
            company.id, result.found, result.by_type,
        )
        return result


def discover_for_company(company_id: int) -> DiscoveryResult:
    """Удобная функция: открывает сессию и запускает discovery."""
    with get_session() as session:
        company = session.get(Company, company_id)
        if company is None:
            logger.warning("discover_for_company: company_id=%d не найдена", company_id)
            return DiscoveryResult(company_id=company_id)
        svc = ContactDiscoveryService()
        return svc.discover(session, company)
