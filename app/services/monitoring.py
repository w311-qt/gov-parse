"""Сервис мониторинга: загрузка и сохранение тендеров из источника."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Iterable

from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Tender, TenderParticipation
from app.db.session import get_session
from app.services.companies import upsert_company, add_contacts
from app.services.dedup import find_tender, is_duplicate
from app.services.filters import matches_profiles
from app.services.normalize import normalized_fields
from app.sources.base import RawTender, TenderSource

logger = logging.getLogger(__name__)


@dataclass
class IngestResult:
    new: int = 0
    duplicates: int = 0
    filtered: int = 0
    errors: int = 0
    new_tenders: list[int] = field(default_factory=list)


class MonitoringService:
    def __init__(
        self,
        source: TenderSource,
        regions: list[str] | None = None,
        keywords: list[str] | None = None,
        profiles: list[dict] | None = None,
    ) -> None:
        self.source = source
        if profiles is not None:
            self.profiles = profiles
        else:
            # Legacy-вход: один набор из regions/keywords (или настроек по умолчанию).
            r = regions if regions is not None else settings.region_list
            k = keywords if keywords is not None else settings.keyword_list
            self.profiles = [{"regions": r, "keywords": k, "law": None}] if (r or k) else []

    def ingest(self, session: Session, raws: Iterable[RawTender] | None = None) -> IngestResult:
        """raws — уже загруженные тендеры (иначе берутся из source.fetch())."""
        result = IngestResult()

        for raw in (raws if raws is not None else self.source.fetch()):
            try:
                # --- фильтрация ---
                if not matches_profiles(raw, self.profiles):
                    result.filtered += 1
                    continue

                # --- дедупликация ---
                existing = find_tender(session, raw.tender_number)
                if existing is not None:
                    # Обновляем статус, если он изменился
                    new_status = raw.status or "active"
                    if existing.status != new_status:
                        existing.status = new_status
                        logger.debug(
                            "Обновлён статус тендера %s → %s",
                            raw.tender_number, new_status,
                        )
                    result.duplicates += 1
                    continue

                # --- создание тендера ---
                tender = Tender(**normalized_fields(raw))
                session.add(tender)
                session.flush()  # получаем tender.id

                # --- upsert компаний, строим inn → company_id ---
                inn_map: dict[str, int] = {}
                for company_data in raw.companies:
                    company = upsert_company(session, company_data)
                    if company and company.inn:
                        inn_map[company.inn] = company.id
                    # Сохраняем контакты из company_data["contacts"] (если есть)
                    if company and company_data.get("contacts"):
                        add_contacts(session, company, company_data["contacts"])

                # --- participations ---
                all_inns = set(raw.participants) | set(raw.winners)
                for inn in all_inns:
                    from app.db.models import Company as CompanyModel
                    # Резолвим компанию: сначала из inn_map, потом из БД
                    company_id = inn_map.get(inn)
                    if company_id is None:
                        c = session.query(CompanyModel).filter(
                            CompanyModel.inn == inn
                        ).first()
                        if c:
                            company_id = c.id

                    if company_id is None:
                        continue

                    # Проверяем, нет ли уже такой участия
                    exists = session.query(TenderParticipation).filter_by(
                        tender_id=tender.id,
                        company_id=company_id,
                    ).first()
                    if exists:
                        continue

                    session.add(TenderParticipation(
                        tender_id=tender.id,
                        company_id=company_id,
                        is_winner=(inn in raw.winners),
                    ))

                session.flush()
                result.new += 1
                result.new_tenders.append(tender.id)

            except Exception as exc:
                logger.error(
                    "Ошибка при обработке тендера %s: %s",
                    getattr(raw, "tender_number", "?"), exc, exc_info=True,
                )
                result.errors += 1

        logger.info(
            "[%s] Итог: новых=%d, дублей=%d, отфильтровано=%d, ошибок=%d",
            self.source.name, result.new, result.duplicates,
            result.filtered, result.errors,
        )
        return result


def run_ingest(source: TenderSource | None = None) -> IngestResult:
    """Удобная обёртка: открывает сессию и запускает ingest."""
    from app.sources.fixture import FixtureSource
    src = source or FixtureSource()
    svc = MonitoringService(src)
    with get_session() as session:
        return svc.ingest(session)
