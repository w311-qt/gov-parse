"""Оркестрация пайплайна: мониторинг → анализ → разведка → контакты → уведомления."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app import prefs
from app.contacts.discovery import ContactDiscoveryService
from app.db.models import Tender
from app.db.session import get_session
from app.services.analysis import ensure_category
from app.services.intelligence import build_candidates
from app.sources.base import TenderSource
from app.sources.factory import build_source

logger = logging.getLogger(__name__)


@dataclass
class HistoryIngestSummary:
    """Итог исторического ингеста контрактов."""
    new: int = 0
    duplicates: int = 0
    filtered: int = 0
    errors: int = 0


@dataclass
class ProcessedTender:
    tender_id: int
    tender_number: str
    candidate_count: int
    contacts_found: int


def process_tender(
    session: Session,
    tender: Tender,
    discovery: ContactDiscoveryService,
    discovered: set[int] | None = None,
) -> ProcessedTender:
    """Анализ одного тендера: категория → кандидаты → контакты.

    discovered — id компаний, уже проверенных в этом цикле: их сайты не обходим повторно.
    """
    discovered = set() if discovered is None else discovered
    ensure_category(session, tender)
    candidates = build_candidates(session, tender, top_n=5)
    contacts_total = 0
    for tc in candidates:
        company = tc.company
        if company and company.id not in discovered:
            discovered.add(company.id)
            result = discovery.discover(session, company)
            contacts_total += result.found
    return ProcessedTender(
        tender_id=tender.id,
        tender_number=tender.tender_number,
        candidate_count=len(candidates),
        contacts_found=contacts_total,
    )


async def run_pipeline(
    notifier=None,
    source: TenderSource | None = None,
) -> list[ProcessedTender]:
    """
    Полный цикл: ingest → process → notify.
    Один сбой тендера не прерывает весь батч.
    """
    from app.services.monitoring import MonitoringService

    src = source or build_source()
    discovery = ContactDiscoveryService()
    discovered: set[int] = set()
    results: list[ProcessedTender] = []

    # fetch синхронный и может долго ждать (лимиты API) — не блокируем event loop бота.
    raws = await asyncio.to_thread(lambda: list(src.fetch()))

    with get_session() as session:
        # Фильтрация теперь персональная и происходит при выдаче (/digest и т.п.),
        # поэтому в БД складываем широкий пул без фильтра по пользователю.
        svc = MonitoringService(src, profiles=[])
        ingest = svc.ingest(session, raws)
        session.commit()  # обработка ниже долгая — не держим блокировку SQLite
        logger.info(
            "Ingest завершён: новых=%d, дублей=%d, отфильтровано=%d, ошибок=%d",
            ingest.new, ingest.duplicates, ingest.filtered, ingest.errors,
        )

        for tid in ingest.new_tenders:
            try:
                tender = session.get(Tender, tid)
                if tender is None:
                    logger.warning("Тендер id=%d не найден после ingest", tid)
                    continue
                pt = await asyncio.to_thread(
                    process_tender, session, tender, discovery, discovered
                )
                session.commit()
                results.append(pt)

                if notifier is not None:
                    from app.bot import cards
                    card = cards.render_tender_card(session, tender)
                    await notifier.broadcast(card)
            except Exception as exc:
                session.rollback()
                logger.error("Ошибка обработки тендера id=%d: %s", tid, exc, exc_info=True)

    total_candidates = sum(r.candidate_count for r in results)
    total_contacts = sum(r.contacts_found for r in results)
    logger.info(
        "Пайплайн завершён: тендеров=%d, кандидатов=%d, контактов=%d, уведомлений=%d",
        len(results), total_candidates, total_contacts,
        len(results) if notifier else 0,
    )
    from app.runtime_state import touch_monitor
    touch_monitor()
    return results


def run_pipeline_sync(notifier=None, source: TenderSource | None = None) -> list[ProcessedTender]:
    """Синхронная обёртка для планировщика."""
    return asyncio.run(run_pipeline(notifier=notifier, source=source))


async def run_history_ingest(source: TenderSource | None = None) -> HistoryIngestSummary:
    """
    Исторический ингест контрактов: только ingest, без process_tender/discovery.
    Строит базу знаний (Company + winner Participation) для последующего подбора кандидатов.
    source по умолчанию = build_history_source().
    """
    from app.sources.factory import build_history_source
    from app.services.monitoring import MonitoringService

    src = source or build_history_source()

    with get_session() as session:
        svc = MonitoringService(
            src,
            # Исполнители работают межрегионально; региональная близость
            # учитывается в скоринге, а не жёстко фильтрует историю.
            # Берём объединение ключевых слов всех наборов, без региона/закона.
            profiles=[{"regions": [], "keywords": prefs.get_all_keywords(), "law": None}]
            if prefs.get_all_keywords() else [],
        )
        ingest = svc.ingest(session)

    logger.info(
        "run_history_ingest завершён: новых=%d, дублей=%d, отфильтровано=%d, ошибок=%d",
        ingest.new, ingest.duplicates, ingest.filtered, ingest.errors,
    )
    from app.runtime_state import touch_history
    touch_history()
    return HistoryIngestSummary(
        new=ingest.new,
        duplicates=ingest.duplicates,
        filtered=ingest.filtered,
        errors=ingest.errors,
    )


async def run_backfill(
    search_string: str | None = None,
    fz44: bool = True,
    fz223: bool = False,
    max_results: int = 50,
) -> HistoryIngestSummary:
    """
    Одноразовый ретроспективный ингест контрактов с явными параметрами поиска.
    Возвращает HistoryIngestSummary с количеством новых/дублей/ошибок.
    """
    from app.sources.eis.portal import EisContractsSearchSource

    src = EisContractsSearchSource(
        search_string=search_string,
        fz44=fz44,
        fz223=fz223,
        max_results=max_results,
    )
    logger.info(
        "run_backfill: EisContractsSearchSource (search=%r, fz44=%s, fz223=%s, max=%d)",
        search_string, fz44, fz223, max_results,
    )
    return await run_history_ingest(source=src)


def run_history_ingest_sync(source: TenderSource | None = None) -> HistoryIngestSummary:
    """Синхронная обёртка для run_history_ingest."""
    return asyncio.run(run_history_ingest(source=source))


def run_backfill_sync(
    search_string: str | None = None,
    fz44: bool = True,
    fz223: bool = False,
    max_results: int = 50,
) -> HistoryIngestSummary:
    """Синхронная обёртка для run_backfill."""
    return asyncio.run(run_backfill(search_string=search_string, fz44=fz44, fz223=fz223, max_results=max_results))
