"""
Integration tests: EIS notice parser + EisNoticesSource.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.sources.base import RawTender
from app.sources.eis.parse_notice import (
    ParsedNotice,
    SearchHit,
    parse_notice_card,
    parse_search_results,
    to_raw_tender,
)

# ---------------------------------------------------------------------------
# Фикстуры с образцами HTML
# ---------------------------------------------------------------------------

_SAMPLES = Path(__file__).resolve().parent.parent.parent / "data" / "eis_samples"

_SEARCH_HTML = (_SAMPLES / "search_results.html").read_text(encoding="utf-8")
_NOTICE_HTML = (_SAMPLES / "notice_ea20.html").read_text(encoding="utf-8")

_NOTICE_URL = (
    "https://zakupki.gov.ru/epz/order/notice/ea20/view/common-info.html"
    "?regNumber=0373200027426001105"
)


# ---------------------------------------------------------------------------
# Тесты parse_search_results
# ---------------------------------------------------------------------------

class TestParseSearchResults:
    @pytest.fixture(scope="class")
    def hits(self) -> list[SearchHit]:
        return parse_search_results(_SEARCH_HTML)

    def test_count(self, hits: list[SearchHit]) -> None:
        assert len(hits) == 10

    def test_first_reg_number(self, hits: list[SearchHit]) -> None:
        assert hits[0].reg_number == "0142200001326012384"

    def test_first_notice_type(self, hits: list[SearchHit]) -> None:
        assert hits[0].notice_type == "ea20"

    def test_first_law(self, hits: list[SearchHit]) -> None:
        assert hits[0].law == "44"

    def test_all_have_law(self, hits: list[SearchHit]) -> None:
        for h in hits:
            assert h.law is not None, f"law is None for {h.reg_number}"

    def test_first_title(self, hits: list[SearchHit]) -> None:
        assert hits[0].title is not None
        assert "жилого" in hits[0].title.lower() or len(hits[0].title) > 5

    def test_first_customer(self, hits: list[SearchHit]) -> None:
        assert hits[0].customer is not None
        assert "САМАРСКОЙ" in hits[0].customer

    def test_first_budget(self, hits: list[SearchHit]) -> None:
        assert hits[0].budget is not None
        assert abs(hits[0].budget - 5_151_960.30) < 0.1

    def test_reg_numbers_are_19_digits(self, hits: list[SearchHit]) -> None:
        for h in hits:
            assert len(h.reg_number) == 19, f"bad reg_number: {h.reg_number}"
            assert h.reg_number.isdigit()

    def test_second_type(self, hits: list[SearchHit]) -> None:
        assert hits[1].notice_type == "zk20"

    def test_second_reg_number(self, hits: list[SearchHit]) -> None:
        assert hits[1].reg_number == "0163200000326003148"


# ---------------------------------------------------------------------------
# Тесты parse_notice_card
# ---------------------------------------------------------------------------

class TestParseNoticeCard:
    @pytest.fixture(scope="class")
    def pn(self) -> ParsedNotice:
        return parse_notice_card(_NOTICE_HTML, source_url=_NOTICE_URL)

    def test_notice_number(self, pn: ParsedNotice) -> None:
        assert pn.notice_number == "0373200027426001105"

    def test_title_contains_stent(self, pn: ParsedNotice) -> None:
        assert pn.title is not None
        assert "стент-графт" in pn.title.lower()

    def test_region(self, pn: ParsedNotice) -> None:
        assert pn.region == "Москва"

    def test_budget(self, pn: ParsedNotice) -> None:
        assert pn.budget is not None
        assert abs(pn.budget - 8_607_716.70) < 0.1

    def test_customer_contains_moskvy(self, pn: ParsedNotice) -> None:
        assert pn.customer is not None
        assert "ГОРОДА МОСКВЫ" in pn.customer

    def test_customer_email(self, pn: ParsedNotice) -> None:
        assert pn.customer_email == "gkb-yudina@zdrav.mos.ru"

    def test_customer_phone(self, pn: ParsedNotice) -> None:
        # Телефон «7-499-6122938» нормализуется в +74996122938
        assert pn.customer_phone is not None
        assert pn.customer_phone.startswith("+7")

    def test_deadline(self, pn: ParsedNotice) -> None:
        assert pn.deadline == datetime(2026, 6, 10, 9, 0)

    def test_publish_date(self, pn: ParsedNotice) -> None:
        assert pn.publish_date == datetime(2026, 6, 1, 15, 41)

    def test_procurement_method(self, pn: ParsedNotice) -> None:
        assert pn.procurement_method == "Электронный аукцион"

    def test_notice_number_from_html_when_not_passed(self) -> None:
        """Если notice_number не передан — извлекается из HTML."""
        pn = parse_notice_card(_NOTICE_HTML)
        assert pn.notice_number == "0373200027426001105"

    def test_notice_type_from_param(self, pn: ParsedNotice) -> None:
        """notice_type берётся из параметра (в HTML его нет)."""
        pn2 = parse_notice_card(
            _NOTICE_HTML, notice_type="ea20", law="44",
            notice_number="0373200027426001105",
        )
        assert pn2.notice_type == "ea20"
        assert pn2.law == "44"


# ---------------------------------------------------------------------------
# Тесты to_raw_tender
# ---------------------------------------------------------------------------

class TestToRawTender:
    @pytest.fixture(scope="class")
    def raw(self) -> RawTender:
        pn = parse_notice_card(
            _NOTICE_HTML,
            source_url=_NOTICE_URL,
            notice_number="0373200027426001105",
            notice_type="ea20",
            law="44",
        )
        return to_raw_tender(pn, source_url=_NOTICE_URL)

    def test_tender_number(self, raw: RawTender) -> None:
        assert raw.tender_number == "0373200027426001105"

    def test_title(self, raw: RawTender) -> None:
        assert raw.title is not None
        assert len(raw.title) > 10

    def test_region(self, raw: RawTender) -> None:
        assert raw.region == "Москва"

    def test_budget(self, raw: RawTender) -> None:
        assert raw.budget is not None
        assert abs(raw.budget - 8_607_716.70) < 0.1

    def test_law(self, raw: RawTender) -> None:
        assert raw.law == "44"

    def test_winners_empty(self, raw: RawTender) -> None:
        assert raw.winners == []

    def test_participants_empty(self, raw: RawTender) -> None:
        assert raw.participants == []

    def test_customer_company_present(self, raw: RawTender) -> None:
        """Заказчик с телефоном/email попадает в companies как не-победитель."""
        assert len(raw.companies) == 1
        co = raw.companies[0]
        assert co["role"] == "заказчик"
        assert co["inn"] is None

    def test_customer_contacts_in_company(self, raw: RawTender) -> None:
        """Контакты заказчика присутствуют в company dict с source=eis_notice_customer."""
        co = raw.companies[0]
        contacts = co.get("contacts", [])
        types = {c["type"] for c in contacts}
        assert "phone" in types
        assert "email" in types
        for c in contacts:
            assert c.get("source") == "eis_notice_customer"

    def test_status(self, raw: RawTender) -> None:
        assert raw.status == "Подача заявок"

    def test_source_url(self, raw: RawTender) -> None:
        assert raw.source_url == _NOTICE_URL

    def test_publish_date(self, raw: RawTender) -> None:
        assert raw.publish_date == datetime(2026, 6, 1, 15, 41)


# ---------------------------------------------------------------------------
# Тест EisNoticesSource с мок-клиентом
# ---------------------------------------------------------------------------

class TestEisNoticesSource:
    def test_fetch_yields_raw_tenders(self) -> None:
        from app.sources.eis.portal import EisNoticesSource, PortalClient

        mock_client = MagicMock(spec=PortalClient)
        mock_client.get_search_results.return_value = _SEARCH_HTML
        mock_client.get_notice_card.return_value = _NOTICE_HTML
        mock_client.notice_url.return_value = _NOTICE_URL

        source = EisNoticesSource(
            search_string="стент",
            fz44=True,
            fz223=False,
            max_results=10,
            client=mock_client,
        )
        results = list(source.fetch())

        # Ожидаем 10 результатов (по числу карточек в search_results.html)
        assert len(results) == 10

        # Каждый элемент — RawTender
        for rt in results:
            assert isinstance(rt, RawTender)

    def test_fetch_tender_number_set(self) -> None:
        from app.sources.eis.portal import EisNoticesSource, PortalClient

        mock_client = MagicMock(spec=PortalClient)
        mock_client.get_search_results.return_value = _SEARCH_HTML
        mock_client.get_notice_card.return_value = _NOTICE_HTML
        mock_client.notice_url.return_value = _NOTICE_URL

        source = EisNoticesSource(client=mock_client, max_results=1)
        results = list(source.fetch())

        assert len(results) >= 1
        rt = results[0]
        # tender_number из reg_number первой карточки search_results
        assert rt.tender_number == "0142200001326012384"

    def test_fetch_handles_none_search_html(self) -> None:
        from app.sources.eis.portal import EisNoticesSource, PortalClient

        mock_client = MagicMock(spec=PortalClient)
        mock_client.get_search_results.return_value = None

        source = EisNoticesSource(client=mock_client)
        results = list(source.fetch())
        assert results == []

    def test_fetch_handles_none_notice_html(self) -> None:
        from app.sources.eis.portal import EisNoticesSource, PortalClient

        mock_client = MagicMock(spec=PortalClient)
        mock_client.get_search_results.return_value = _SEARCH_HTML
        mock_client.get_notice_card.return_value = None
        mock_client.notice_url.return_value = _NOTICE_URL

        source = EisNoticesSource(client=mock_client, max_results=5)
        results = list(source.fetch())
        # Все карточки None — нет результатов
        assert results == []

    def test_fetch_winners_and_participants_empty(self) -> None:
        """Извещения не имеют победителей/участников-поставщиков."""
        from app.sources.eis.portal import EisNoticesSource, PortalClient

        mock_client = MagicMock(spec=PortalClient)
        mock_client.get_search_results.return_value = _SEARCH_HTML
        mock_client.get_notice_card.return_value = _NOTICE_HTML
        mock_client.notice_url.return_value = _NOTICE_URL

        source = EisNoticesSource(client=mock_client, max_results=2)
        results = list(source.fetch())

        for rt in results:
            assert rt.winners == []
            assert rt.participants == []
