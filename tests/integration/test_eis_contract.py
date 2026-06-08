"""
Integration tests: EIS contract card parser + ingest pipeline.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable
from unittest.mock import MagicMock

import pytest

from app.db.models import Company, Contact, Tender, TenderParticipation
from app.services.monitoring import MonitoringService
from app.sources.base import RawTender, TenderSource
from app.sources.eis.parse_contract import ParsedContract, parse_contract_card, to_raw_tender

_SAMPLE_HTML = (
    Path(__file__).resolve().parent.parent.parent
    / "data" / "eis_samples" / "contract_card.html"
).read_text(encoding="utf-8")

_SOURCE_URL = (
    "https://zakupki.gov.ru/epz/contract/contractCard/common-info.html"
    "?reestrNumber=3890600615826000036"
)


# ---------------------------------------------------------------------------
# Вспомогательный источник для ingest
# ---------------------------------------------------------------------------

class _SingleSource(TenderSource):
    name = "test_eis"

    def __init__(self, raw: RawTender) -> None:
        self._raw = raw

    def fetch(self) -> Iterable[RawTender]:
        yield self._raw


# ---------------------------------------------------------------------------
# Тесты парсинга HTML
# ---------------------------------------------------------------------------

class TestParseContractCard:
    @pytest.fixture(scope="class")
    def pc(self) -> ParsedContract:
        return parse_contract_card(_SAMPLE_HTML, source_url=_SOURCE_URL)

    def test_reestr_number(self, pc: ParsedContract) -> None:
        assert pc.reestr_number == "3890600615826000036"

    def test_notice_number(self, pc: ParsedContract) -> None:
        assert pc.notice_number == "0190300004626000123"

    def test_customer_inn(self, pc: ParsedContract) -> None:
        assert pc.customer_inn == "8906006158"

    def test_supplier_inn(self, pc: ParsedContract) -> None:
        assert pc.supplier_inn == "890604129694"

    def test_supplier_is_ip(self, pc: ParsedContract) -> None:
        assert pc.supplier_is_ip is True

    def test_price(self, pc: ParsedContract) -> None:
        assert pc.price == 2200000.0

    def test_region_not_none(self, pc: ParsedContract) -> None:
        assert pc.region is not None
        assert "Ямало" in pc.region

    def test_law(self, pc: ParsedContract) -> None:
        assert pc.law == "44"

    def test_status(self, pc: ParsedContract) -> None:
        assert pc.status == "Исполнение"

    def test_publish_date(self, pc: ParsedContract) -> None:
        from datetime import datetime
        assert pc.publish_date == datetime(2026, 6, 1, 14, 52)

    def test_customer_name(self, pc: ParsedContract) -> None:
        assert pc.customer_name is not None
        assert "УПРАВЛЕНИЕ КОММУНАЛЬНОГО ЗАКАЗА" in pc.customer_name

    def test_supplier_name(self, pc: ParsedContract) -> None:
        assert pc.supplier_name == "ЗЛАТОВА ЛЮБОВЬ МИХАЙЛОВНА"

    def test_supplier_phone(self, pc: ParsedContract) -> None:
        assert pc.supplier_phone == "+79220573649"

    def test_supplier_email(self, pc: ParsedContract) -> None:
        assert pc.supplier_email == "lyuba.zlatova@mail.ru"

    def test_place_of_delivery(self, pc: ParsedContract) -> None:
        assert pc.place_of_delivery is not None
        assert "Муравленко" in pc.place_of_delivery


# ---------------------------------------------------------------------------
# Тест to_raw_tender
# ---------------------------------------------------------------------------

class TestToRawTender:
    @pytest.fixture(scope="class")
    def raw(self) -> RawTender:
        pc = parse_contract_card(_SAMPLE_HTML, source_url=_SOURCE_URL)
        return to_raw_tender(pc, source_url=_SOURCE_URL)

    def test_tender_number_is_notice_number(self, raw: RawTender) -> None:
        assert raw.tender_number == "0190300004626000123"

    def test_title_set(self, raw: RawTender) -> None:
        assert raw.title and len(raw.title) > 10

    def test_winner_is_supplier_inn(self, raw: RawTender) -> None:
        assert "890604129694" in raw.winners

    def test_participant_is_supplier_inn(self, raw: RawTender) -> None:
        assert "890604129694" in raw.participants

    def test_company_dict_present(self, raw: RawTender) -> None:
        assert len(raw.companies) == 1
        co = raw.companies[0]
        assert co["inn"] == "890604129694"
        assert "ЗЛАТОВА" in co["name"]

    def test_company_contacts_present(self, raw: RawTender) -> None:
        co = raw.companies[0]
        contacts = co.get("contacts", [])
        types = {c["type"] for c in contacts}
        assert "phone" in types
        assert "email" in types

    def test_law(self, raw: RawTender) -> None:
        assert raw.law == "44"

    def test_source_url(self, raw: RawTender) -> None:
        assert raw.source_url == _SOURCE_URL


# ---------------------------------------------------------------------------
# Тесты ingest в БД
# ---------------------------------------------------------------------------

class TestIngestEisContract:
    @pytest.fixture()
    def ingested(self, db):
        """Ингестирует одну карточку и возвращает сессию."""
        pc = parse_contract_card(_SAMPLE_HTML, source_url=_SOURCE_URL)
        raw = to_raw_tender(pc, source_url=_SOURCE_URL)
        svc = MonitoringService(_SingleSource(raw), regions=[], keywords=[])
        result = svc.ingest(db)
        db.commit()
        assert result.new == 1
        assert result.errors == 0
        return db

    def test_tender_created(self, ingested) -> None:
        t = ingested.query(Tender).filter_by(tender_number="0190300004626000123").first()
        assert t is not None

    def test_tender_budget(self, ingested) -> None:
        t = ingested.query(Tender).filter_by(tender_number="0190300004626000123").first()
        assert float(t.budget) == 2200000.0

    def test_tender_law(self, ingested) -> None:
        t = ingested.query(Tender).filter_by(tender_number="0190300004626000123").first()
        assert t.law == "44"

    def test_tender_region(self, ingested) -> None:
        t = ingested.query(Tender).filter_by(tender_number="0190300004626000123").first()
        assert t.region is not None

    def test_company_created(self, ingested) -> None:
        c = ingested.query(Company).filter_by(inn="890604129694").first()
        assert c is not None
        assert "ЗЛАТОВА" in c.name

    def test_participation_winner(self, ingested) -> None:
        t = ingested.query(Tender).filter_by(tender_number="0190300004626000123").first()
        c = ingested.query(Company).filter_by(inn="890604129694").first()
        part = ingested.query(TenderParticipation).filter_by(
            tender_id=t.id, company_id=c.id
        ).first()
        assert part is not None
        assert part.is_winner is True

    def test_contacts_phone(self, ingested) -> None:
        c = ingested.query(Company).filter_by(inn="890604129694").first()
        phone = ingested.query(Contact).filter_by(
            company_id=c.id, type="phone"
        ).first()
        assert phone is not None
        assert phone.value == "+79220573649"
        assert phone.source == "eis_contract"
        assert phone.verified is True

    def test_contacts_email(self, ingested) -> None:
        c = ingested.query(Company).filter_by(inn="890604129694").first()
        email = ingested.query(Contact).filter_by(
            company_id=c.id, type="email"
        ).first()
        assert email is not None
        assert email.value == "lyuba.zlatova@mail.ru"

    def test_second_ingest_is_duplicate(self, ingested) -> None:
        pc = parse_contract_card(_SAMPLE_HTML, source_url=_SOURCE_URL)
        raw = to_raw_tender(pc, source_url=_SOURCE_URL)
        svc = MonitoringService(_SingleSource(raw), regions=[], keywords=[])
        result2 = svc.ingest(ingested)
        assert result2.new == 0
        assert result2.duplicates == 1


# ---------------------------------------------------------------------------
# Тест расширения add_contacts (синтетический)
# ---------------------------------------------------------------------------

class TestAddContacts:
    def test_add_contacts_synthetic(self, db) -> None:
        from app.services.companies import add_contacts, upsert_company

        co = upsert_company(db, {"name": "ТестКомпания", "inn": "7707083893"})
        db.flush()

        contacts_data = [
            {"type": "phone", "value": "+79001234567"},
            {"type": "email", "value": "test@example-co.ru"},
        ]
        add_contacts(db, co, contacts_data, source="eis_contract")
        db.flush()

        rows = db.query(Contact).filter_by(company_id=co.id).all()
        assert len(rows) == 2
        types = {r.type for r in rows}
        assert types == {"phone", "email"}
        for r in rows:
            assert r.confidence_score == 0.8
            assert r.verified is True
            assert r.source == "eis_contract"

    def test_add_contacts_dedup(self, db) -> None:
        from app.services.companies import add_contacts, upsert_company

        co = upsert_company(db, {"name": "ТестДедуп", "inn": "7707083894"})
        db.flush()

        data = [{"type": "phone", "value": "+79009998877"}]
        add_contacts(db, co, data)
        add_contacts(db, co, data)  # повторно
        db.flush()

        rows = db.query(Contact).filter_by(company_id=co.id, type="phone").all()
        assert len(rows) == 1  # без дублей

    def test_ingest_without_contacts_unchanged(self, db) -> None:
        """Компании без contacts ведут себя как прежде."""
        from app.sources.fixture import FixtureSource

        svc = MonitoringService(FixtureSource(), regions=[], keywords=[])
        result = svc.ingest(db)
        db.commit()
        assert result.new == 6
        assert result.errors == 0


# ---------------------------------------------------------------------------
# Тест EisPortalSource с мок-клиентом
# ---------------------------------------------------------------------------

class TestEisPortalSource:
    def test_fetch_yields_raw_tender(self) -> None:
        from app.sources.eis.portal import EisPortalSource, PortalClient

        mock_client = MagicMock(spec=PortalClient)
        mock_client.get_contract_card.return_value = _SAMPLE_HTML
        mock_client.contract_url.return_value = _SOURCE_URL

        source = EisPortalSource(
            reestr_numbers=["3890600615826000036"],
            client=mock_client,
        )
        results = list(source.fetch())
        assert len(results) == 1
        raw = results[0]
        assert raw.tender_number == "0190300004626000123"
        assert raw.law == "44"

    def test_fetch_handles_none_html(self) -> None:
        from app.sources.eis.portal import EisPortalSource, PortalClient

        mock_client = MagicMock(spec=PortalClient)
        mock_client.get_contract_card.return_value = None
        mock_client.contract_url.return_value = _SOURCE_URL

        source = EisPortalSource(
            reestr_numbers=["9999999999999999999"],
            client=mock_client,
        )
        results = list(source.fetch())
        assert results == []
