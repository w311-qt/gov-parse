"""
Integration tests для run_history_ingest:
- INGEST-ONLY: companies + winner participations создаются
- НЕТ discovery/candidates
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

import pytest

from app.db.models import Company, TenderCandidate, TenderParticipation
from app.sources.base import RawTender, TenderSource
from app.sources.eis.parse_contract import parse_contract_card, to_raw_tender

_CONTRACT_HTML = (
    Path(__file__).resolve().parent.parent.parent
    / "data" / "eis_samples" / "contract_card.html"
).read_text(encoding="utf-8")

_SOURCE_URL = (
    "https://zakupki.gov.ru/epz/contract/contractCard/common-info.html"
    "?reestrNumber=3890600615826000036"
)


class _FixedSource(TenderSource):
    """Источник с фиксированным набором RawTender."""
    name = "test_history"

    def __init__(self, tenders: list[RawTender]) -> None:
        self._tenders = tenders

    def fetch(self) -> Iterable[RawTender]:
        yield from self._tenders


@pytest.fixture()
def contract_raw() -> RawTender:
    pc = parse_contract_card(_CONTRACT_HTML, source_url=_SOURCE_URL)
    return to_raw_tender(pc, source_url=_SOURCE_URL)


@pytest.fixture()
def history_ingested(db, contract_raw: RawTender):
    """Запускает run_history_ingest с инжектированным источником."""
    import asyncio
    from app.pipeline import run_history_ingest

    src = _FixedSource([contract_raw])
    summary = asyncio.run(run_history_ingest(source=src))
    db.commit()
    return db, summary


class TestRunHistoryIngest:
    def test_ingest_creates_company(self, history_ingested) -> None:
        """Поставщик контракта сохраняется как Company."""
        session, summary = history_ingested
        c = session.query(Company).filter_by(inn="890604129694").first()
        assert c is not None

    def test_ingest_creates_winner_participation(self, history_ingested) -> None:
        """Поставщик отмечается как победитель в TenderParticipation."""
        session, summary = history_ingested
        winner_parts = session.query(TenderParticipation).filter_by(is_winner=True).all()
        assert len(winner_parts) >= 1

    def test_ingest_no_candidates_created(self, history_ingested) -> None:
        """Исторический ингест НЕ создаёт TenderCandidate (только ingest, не process)."""
        session, summary = history_ingested
        count = session.query(TenderCandidate).count()
        assert count == 0

    def test_ingest_summary_new_count(self, history_ingested) -> None:
        """summary.new == 1 для одного нового контракта."""
        session, summary = history_ingested
        assert summary.new == 1
        assert summary.errors == 0

    def test_ingest_summary_duplicate_on_second_run(self, history_ingested, contract_raw: RawTender) -> None:
        """Повторный ингест того же контракта → duplicate, не new."""
        import asyncio
        from app.pipeline import run_history_ingest

        session, _ = history_ingested
        src = _FixedSource([contract_raw])
        summary2 = asyncio.run(run_history_ingest(source=src))
        assert summary2.new == 0
        assert summary2.duplicates == 1


class TestRunBackfill:
    def test_backfill_creates_company(self, db) -> None:
        """run_backfill с инжектированным источником создаёт компании."""
        import asyncio
        from app.pipeline import run_history_ingest

        pc = parse_contract_card(_CONTRACT_HTML, source_url=_SOURCE_URL)
        raw = to_raw_tender(pc, source_url=_SOURCE_URL)
        src = _FixedSource([raw])

        summary = asyncio.run(run_history_ingest(source=src))
        db.commit()

        assert summary.new == 1
        c = db.query(Company).filter_by(inn="890604129694").first()
        assert c is not None
