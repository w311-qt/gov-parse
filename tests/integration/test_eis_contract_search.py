"""
Integration tests: EIS contract search parser + EisContractsSearchSource.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable
from unittest.mock import MagicMock

import pytest

from app.sources.base import RawTender
from app.sources.eis.parse_contract import parse_contract_search_results

_SAMPLES = Path(__file__).resolve().parent.parent.parent / "data" / "eis_samples"
_CONTRACT_HTML = (_SAMPLES / "contract_card.html").read_text(encoding="utf-8")

# ---------------------------------------------------------------------------
# Вспомогательный генератор фейкового HTML с карточками контрактов
# ---------------------------------------------------------------------------

def _make_contract_search_html(reestr_numbers: list[str]) -> str:
    """Строит минимальный HTML страницы поиска с .search-registry-entry-block карточками."""
    cards = "\n".join(
        f'<div class="search-registry-entry-block">'
        f'<a href="/epz/contract/contractCard/common-info.html?reestrNumber={rn}">Контракт {rn}</a>'
        f'</div>'
        for rn in reestr_numbers
    )
    return f"<html><body>{cards}</body></html>"


# ---------------------------------------------------------------------------
# Тесты parse_contract_search_results
# ---------------------------------------------------------------------------

class TestParseContractSearchResults:
    def test_extracts_all_reestr_numbers(self) -> None:
        """Все реестровые номера из карточек извлекаются корректно."""
        numbers = ["1234567890123456789", "9876543210987654321", "1111111111111111111"]
        html = _make_contract_search_html(numbers)
        result = parse_contract_search_results(html)
        assert result == numbers

    def test_deduplicates_numbers(self) -> None:
        """Дублирующиеся номера в HTML дедуплицируются."""
        html = _make_contract_search_html(["1234567890123456789", "1234567890123456789"])
        result = parse_contract_search_results(html)
        assert result == ["1234567890123456789"]

    def test_preserves_order(self) -> None:
        """Порядок реестровых номеров сохраняется."""
        numbers = ["9999999999999999999", "1111111111111111111", "5555555555555555555"]
        html = _make_contract_search_html(numbers)
        result = parse_contract_search_results(html)
        assert result == numbers

    def test_empty_html_returns_empty_list(self) -> None:
        """Пустой HTML без карточек возвращает пустой список."""
        result = parse_contract_search_results("<html><body></body></html>")
        assert result == []

    def test_extracts_from_plain_html_fallback(self) -> None:
        """Fallback: номера в HTML без карточек тоже извлекаются."""
        html = '<html><body><a href="?reestrNumber=3890600615826000036">ссылка</a></body></html>'
        result = parse_contract_search_results(html)
        assert "3890600615826000036" in result

    def test_ignores_short_numbers(self) -> None:
        """Числа короче 19 цифр не попадают в результат."""
        html = '<html><body><a href="?reestrNumber=123456">ссылка</a></body></html>'
        result = parse_contract_search_results(html)
        assert result == []

    def test_numbers_are_19_plus_digits(self) -> None:
        """Все извлечённые номера имеют длину >= 19."""
        numbers = ["1234567890123456789", "9876543210987654321"]
        html = _make_contract_search_html(numbers)
        result = parse_contract_search_results(html)
        for rn in result:
            assert len(rn) >= 19
            assert rn.isdigit()


# ---------------------------------------------------------------------------
# Тесты EisContractsSearchSource с мок-клиентом
# ---------------------------------------------------------------------------

class TestEisContractsSearchSource:
    def test_fetch_yields_raw_tenders(self) -> None:
        """fetch() возвращает RawTender для каждого найденного контракта."""
        from app.sources.eis.portal import EisContractsSearchSource, PortalClient

        search_html = _make_contract_search_html(["3890600615826000036"])
        mock_client = MagicMock(spec=PortalClient)
        mock_client.get_contract_search.return_value = search_html
        mock_client.get_contract_card.return_value = _CONTRACT_HTML
        mock_client.contract_url.return_value = (
            "https://zakupki.gov.ru/epz/contract/contractCard/common-info.html"
            "?reestrNumber=3890600615826000036"
        )

        source = EisContractsSearchSource(
            search_string="ремонт",
            fz44=True,
            fz223=False,
            max_results=10,
            client=mock_client,
        )
        results = list(source.fetch())

        assert len(results) == 1
        assert isinstance(results[0], RawTender)

    def test_fetch_winners_non_empty(self) -> None:
        """Контракт с поставщиком имеет непустой список победителей."""
        from app.sources.eis.portal import EisContractsSearchSource, PortalClient

        search_html = _make_contract_search_html(["3890600615826000036"])
        mock_client = MagicMock(spec=PortalClient)
        mock_client.get_contract_search.return_value = search_html
        mock_client.get_contract_card.return_value = _CONTRACT_HTML
        mock_client.contract_url.return_value = (
            "https://zakupki.gov.ru/epz/contract/contractCard/common-info.html"
            "?reestrNumber=3890600615826000036"
        )

        source = EisContractsSearchSource(client=mock_client, max_results=5)
        results = list(source.fetch())

        assert len(results) == 1
        rt = results[0]
        assert len(rt.winners) > 0

    def test_fetch_handles_none_search_html(self) -> None:
        """Пустой ответ поиска → пустой список."""
        from app.sources.eis.portal import EisContractsSearchSource, PortalClient

        mock_client = MagicMock(spec=PortalClient)
        mock_client.get_contract_search.return_value = None

        source = EisContractsSearchSource(client=mock_client)
        results = list(source.fetch())
        assert results == []

    def test_fetch_handles_none_contract_html(self) -> None:
        """None HTML карточки контракта → карточка пропускается без ошибки."""
        from app.sources.eis.portal import EisContractsSearchSource, PortalClient

        search_html = _make_contract_search_html(["9999999999999999999"])
        mock_client = MagicMock(spec=PortalClient)
        mock_client.get_contract_search.return_value = search_html
        mock_client.get_contract_card.return_value = None
        mock_client.contract_url.return_value = "https://zakupki.gov.ru/?reestrNumber=9999999999999999999"

        source = EisContractsSearchSource(client=mock_client)
        results = list(source.fetch())
        assert results == []

    def test_fetch_respects_max_results(self) -> None:
        """max_results ограничивает число обрабатываемых контрактов."""
        from app.sources.eis.portal import EisContractsSearchSource, PortalClient

        numbers = [f"100000000000000000{i}" for i in range(5)]
        search_html = _make_contract_search_html(numbers)
        mock_client = MagicMock(spec=PortalClient)
        mock_client.get_contract_search.return_value = search_html
        mock_client.get_contract_card.return_value = _CONTRACT_HTML
        mock_client.contract_url.return_value = "https://zakupki.gov.ru/?reestrNumber=x"

        source = EisContractsSearchSource(client=mock_client, max_results=2)
        results = list(source.fetch())
        assert len(results) == 2

    def test_source_name(self) -> None:
        """Имя источника = 'eis_contracts_search'."""
        from app.sources.eis.portal import EisContractsSearchSource
        src = EisContractsSearchSource()
        assert src.name == "eis_contracts_search"
