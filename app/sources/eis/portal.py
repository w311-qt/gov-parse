"""EIS PortalClient + EisPortalSource / EisNoticesSource — транспортный слой.

Фетч карточек контрактов и извещений с zakupki.gov.ru.
Сетевые вызовы выполняются пользователем; офлайн-тесты используют мок-клиент.
"""
from __future__ import annotations

import logging
import ssl
import time
from pathlib import Path
from typing import Iterable
from urllib.parse import urlencode, quote

import certifi
import httpx

from app.sources.base import RawTender, TenderSource
from app.sources.eis.parse_contract import parse_contract_card, parse_contract_search_results
from app.sources.eis.parse_contract import to_raw_tender as _contract_to_raw
from app.sources.eis.parse_notice import (
    parse_search_results,
    parse_notice_card,
    to_raw_tender as _notice_to_raw,
)

logger = logging.getLogger(__name__)

_BASE_URL = "https://zakupki.gov.ru"
_CONTRACT_CARD_PATH = "/epz/contract/contractCard/common-info.html"
_SEARCH_PATH = "/epz/order/extendedsearch/results.html"
_CONTRACT_SEARCH_PATH = "/epz/contract/search/results.html"

# Допустимые значения recordsPerPage на портале ЕИС.
# Портал игнорирует произвольные значения (напр. "_5") и возвращает гигантский дефолт.
_VALID_PAGE_SIZES = (10, 20, 50)


def _eis_page_size(requested: int) -> int:
    """Возвращает наименьший допустимый размер страницы ЕИС, не меньший requested.

    Максимум — 50; если requested > 50, возвращает 50.
    """
    for size in _VALID_PAGE_SIZES:
        if size >= requested:
            return size
    return _VALID_PAGE_SIZES[-1]

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
}

# zakupki.gov.ru подписан корнем Минцифры, которого нет в certifi.
_RU_ROOT_CA = Path(__file__).with_name("russian_trusted_root_ca.pem")


def _ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=certifi.where())
    ctx.load_verify_locations(cafile=str(_RU_ROOT_CA))
    return ctx


class PortalClient:
    """HTTP-клиент для портала zakupki.gov.ru.

    Вежливый к порталу: выдерживает минимальный интервал между запросами и
    повторяет запрос при 429 Too Many Requests с экспоненциальным backoff
    (учитывает заголовок Retry-After). Портал троттлит при частых обращениях
    подряд (массовая выгрузка карточек) — без пауз отдаёт 429.
    """

    def __init__(
        self,
        client: httpx.Client | None = None,
        min_interval: float = 0.3,
        max_retries: int = 4,
    ) -> None:
        self._client = client or httpx.Client(
            headers=_HEADERS,
            follow_redirects=True,
            timeout=30.0,
            verify=_ssl_context(),
        )
        self._min_interval = min_interval
        self._max_retries = max_retries
        self._last_request_ts = 0.0

    def _get(self, url: str) -> httpx.Response:
        """GET с троттлингом и ретраем на 429.

        Возвращает успешный Response (raise_for_status уже выполнен) либо
        бросает исключение — внешние методы ловят его и логируют как раньше.
        """
        for attempt in range(self._max_retries + 1):
            # Пауза, чтобы не превышать темп и не ловить 429.
            wait = self._min_interval - (time.monotonic() - self._last_request_ts)
            if wait > 0:
                time.sleep(wait)

            response = self._client.get(url)
            self._last_request_ts = time.monotonic()

            if response.status_code == 429 and attempt < self._max_retries:
                retry_after = response.headers.get("Retry-After")
                try:
                    delay = float(retry_after) if retry_after else 0.0
                except ValueError:
                    delay = 0.0
                delay = max(delay, self._min_interval * (2 ** (attempt + 1)))
                logger.warning(
                    "PortalClient: 429 для %s — пауза %.1fs (попытка %d/%d)",
                    url, delay, attempt + 1, self._max_retries,
                )
                time.sleep(delay)
                continue

            response.raise_for_status()
            return response

        # Исчерпали ретраи на 429 — отдаём последнюю ошибку через raise_for_status.
        response.raise_for_status()
        return response

    # ------------------------------------------------------------------
    # URL-строители
    # ------------------------------------------------------------------

    @staticmethod
    def contract_url(reestr_number: str) -> str:
        return f"{_BASE_URL}{_CONTRACT_CARD_PATH}?reestrNumber={reestr_number}"

    @staticmethod
    def search_url(
        search_string: str | None = None,
        fz44: bool = True,
        fz223: bool = False,
        page: int = 1,
        records: int = 10,
        sort_by: str = "UPDATE_DATE",
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> str:
        """
        Строит URL расширенного поиска извещений ЕИС.

        Параметры:
            search_string: строка поиска (URL-кодируется)
            fz44: включить закупки по 44-ФЗ
            fz223: включить закупки по 223-ФЗ
            page: номер страницы (с 1)
            records: количество записей на странице
            sort_by: поле сортировки
            date_from / date_to: диапазон дат размещения «dd.mm.yyyy» (опц.).
                Сужает выдачу на стороне портала; неизвестные значения он
                игнорирует, поэтому точность всё равно держит клиентский фильтр.
        """
        params: list[tuple[str, str]] = []
        if fz44:
            params.append(("fz44", "on"))
        if fz223:
            params.append(("fz223", "on"))
        if search_string:
            params.append(("searchString", search_string))
        params.append(("pageNumber", str(page)))
        params.append(("recordsPerPage", f"_{_eis_page_size(records)}"))
        params.append(("sortBy", sort_by))
        if date_from:
            params.append(("publishDateFrom", date_from))
        if date_to:
            params.append(("publishDateTo", date_to))
        return f"{_BASE_URL}{_SEARCH_PATH}?{urlencode(params, quote_via=quote)}"

    @staticmethod
    def notice_url(notice_type: str, reg_number: str) -> str:
        """Строит URL карточки извещения по типу и регистрационному номеру."""
        return (
            f"{_BASE_URL}/epz/order/notice/{notice_type}/view/common-info.html"
            f"?regNumber={reg_number}"
        )

    @staticmethod
    def contract_search_url(
        search_string: str | None = None,
        fz44: bool = True,
        fz223: bool = False,
        page: int = 1,
        records: int = 10,
        sort_by: str = "BY_UPDATE_DATE",
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> str:
        """
        Строит URL поиска по реестру контрактов ЕИС.

        Параметры:
            search_string: строка поиска (URL-кодируется)
            fz44: включить контракты по 44-ФЗ
            fz223: включить контракты по 223-ФЗ
            page: номер страницы (с 1)
            records: количество записей на странице
            sort_by: поле сортировки
            date_from / date_to: диапазон дат размещения «dd.mm.yyyy» (опц.).
        """
        params: list[tuple[str, str]] = []
        if fz44:
            params.append(("fz44", "on"))
        if fz223:
            params.append(("fz223", "on"))
        if search_string:
            params.append(("searchString", search_string))
        params.append(("pageNumber", str(page)))
        params.append(("recordsPerPage", f"_{_eis_page_size(records)}"))
        params.append(("sortBy", sort_by))
        if date_from:
            params.append(("publishDateFrom", date_from))
        if date_to:
            params.append(("publishDateTo", date_to))
        return f"{_BASE_URL}{_CONTRACT_SEARCH_PATH}?{urlencode(params, quote_via=quote)}"

    # ------------------------------------------------------------------
    # HTTP-методы
    # ------------------------------------------------------------------

    def get_contract_card(self, reestr_number: str) -> str | None:
        """GET карточки контракта; возвращает HTML или None при ошибке."""
        url = self.contract_url(reestr_number)
        try:
            return self._get(url).text
        except Exception as exc:
            logger.error(
                "PortalClient.get_contract_card(%s): %s: %s",
                reestr_number, type(exc).__name__, exc,
            )
            return None

    def get_search_results(
        self,
        search_string: str | None = None,
        fz44: bool = True,
        fz223: bool = False,
        page: int = 1,
        records: int = 10,
        sort_by: str = "UPDATE_DATE",
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> str | None:
        """GET страницы результатов поиска; возвращает HTML или None при ошибке."""
        url = self.search_url(
            search_string, fz44, fz223, page, records, sort_by, date_from, date_to
        )
        try:
            return self._get(url).text
        except Exception as exc:
            logger.error(
                "PortalClient.get_search_results: %s: %s",
                type(exc).__name__, exc,
            )
            return None

    def get_contract_search(
        self,
        search_string: str | None = None,
        fz44: bool = True,
        fz223: bool = False,
        page: int = 1,
        records: int = 10,
        sort_by: str = "BY_UPDATE_DATE",
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> str | None:
        """GET страницы поиска контрактов; возвращает HTML или None при ошибке."""
        url = self.contract_search_url(
            search_string, fz44, fz223, page, records, sort_by, date_from, date_to
        )
        try:
            return self._get(url).text
        except Exception as exc:
            logger.error(
                "PortalClient.get_contract_search: %s: %s",
                type(exc).__name__, exc,
            )
            return None

    def get_notice_card(self, notice_type: str, reg_number: str) -> str | None:
        """GET карточки извещения; возвращает HTML или None при ошибке."""
        url = self.notice_url(notice_type, reg_number)
        try:
            return self._get(url).text
        except Exception as exc:
            logger.error(
                "PortalClient.get_notice_card(%s/%s): %s: %s",
                notice_type, reg_number, type(exc).__name__, exc,
            )
            return None

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "PortalClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


# ---------------------------------------------------------------------------
# Источник контрактов (прежний)
# ---------------------------------------------------------------------------

class EisPortalSource(TenderSource):
    """
    Источник тендеров ЕИС: загружает карточки контрактов по реестровым номерам.
    """

    name = "eis_portal"

    def __init__(
        self,
        reestr_numbers: list[str],
        client: PortalClient | None = None,
    ) -> None:
        self._reestr_numbers = reestr_numbers
        self._client = client or PortalClient()

    def fetch(self) -> Iterable[RawTender]:
        for reestr_number in self._reestr_numbers:
            try:
                html = self._client.get_contract_card(reestr_number)
                if not html:
                    continue
                source_url = self._client.contract_url(reestr_number)
                pc = parse_contract_card(html, source_url=source_url)
                yield _contract_to_raw(pc, source_url=source_url)
            except Exception as exc:
                logger.error(
                    "EisPortalSource: ошибка при обработке %s: %s",
                    reestr_number, exc, exc_info=True,
                )


# ---------------------------------------------------------------------------
# Источник извещений (новый)
# ---------------------------------------------------------------------------

class EisNoticesSource(TenderSource):
    """
    Источник тендеров ЕИС: мониторинговый фид извещений (новых закупок).

    Загружает результаты поиска, затем карточки каждого извещения.
    Не требует явного перечисления номеров — обнаруживает новые закупки автоматически.
    """

    name = "eis_notices"

    def __init__(
        self,
        search_string: str | None = None,
        fz44: bool = True,
        fz223: bool = False,
        max_results: int = 10,
        client: PortalClient | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> None:
        self._search_string = search_string
        self._fz44 = fz44
        self._fz223 = fz223
        self._max_results = max_results
        self._client = client or PortalClient()
        self._date_from = date_from
        self._date_to = date_to

    def fetch(self) -> Iterable[RawTender]:
        # 1. Получаем страницу результатов поиска
        search_html = self._client.get_search_results(
            search_string=self._search_string,
            fz44=self._fz44,
            fz223=self._fz223,
            records=self._max_results,
            date_from=self._date_from,
            date_to=self._date_to,
        )
        if not search_html:
            logger.warning("EisNoticesSource: пустой ответ на запрос поиска")
            return

        hits = parse_search_results(search_html)
        logger.info("EisNoticesSource: найдено %d извещений в выдаче", len(hits))

        # 2. Для каждого hit загружаем карточку и парсим
        for hit in hits[: self._max_results]:
            try:
                notice_html = self._client.get_notice_card(
                    hit.notice_type, hit.reg_number
                )
                if not notice_html:
                    logger.warning(
                        "EisNoticesSource: нет HTML для извещения %s/%s",
                        hit.notice_type, hit.reg_number,
                    )
                    continue

                source_url = self._client.notice_url(hit.notice_type, hit.reg_number)
                pn = parse_notice_card(
                    notice_html,
                    source_url=source_url,
                    notice_number=hit.reg_number,
                    notice_type=hit.notice_type,
                    law=hit.law,
                )
                yield _notice_to_raw(pn, source_url=source_url)

            except Exception as exc:
                logger.error(
                    "EisNoticesSource: ошибка при обработке %s/%s: %s",
                    hit.notice_type, hit.reg_number, exc, exc_info=True,
                )


class MultiSearchNoticesSource(TenderSource):
    """Несколько поисков извещений ЕИС — по одному на каждое ключевое слово.

    Нужен, чтобы запрос к ЕИС определялся ключевыми словами пользователей
    (объединение всех наборов), а не единственной строкой из .env. Использует
    один общий PortalClient и дедуплицирует тендеры по номеру внутри прохода;
    повторную дедупликацию против БД делает MonitoringService.
    """

    name = "eis_notices"

    def __init__(
        self,
        search_strings: list[str],
        fz44: bool = True,
        fz223: bool = False,
        max_results: int = 10,
        client: PortalClient | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> None:
        self._search_strings = search_strings
        self._fz44 = fz44
        self._fz223 = fz223
        self._max_results = max_results
        self._client = client or PortalClient()
        self._date_from = date_from
        self._date_to = date_to

    def fetch(self) -> Iterable[RawTender]:
        seen: set[str] = set()
        for s in self._search_strings:
            sub = EisNoticesSource(
                search_string=s,
                fz44=self._fz44,
                fz223=self._fz223,
                max_results=self._max_results,
                client=self._client,  # переиспользуем соединение
                date_from=self._date_from,
                date_to=self._date_to,
            )
            for raw in sub.fetch():
                if raw.tender_number in seen:
                    continue
                seen.add(raw.tender_number)
                yield raw


# ---------------------------------------------------------------------------
# Источник контрактов по поисковому запросу (история побед)
# ---------------------------------------------------------------------------

class EisContractsSearchSource(TenderSource):
    """
    Источник тендеров ЕИС: поиск контрактов по строке — для построения истории побед.

    Загружает страницу реестра контрактов, извлекает реестровые номера,
    затем для каждого загружает карточку контракта.
    """

    name = "eis_contracts_search"

    def __init__(
        self,
        search_string: str | None = None,
        fz44: bool = True,
        fz223: bool = False,
        max_results: int = 10,
        client: PortalClient | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> None:
        self._search_string = search_string
        self._fz44 = fz44
        self._fz223 = fz223
        self._max_results = max_results
        self._client = client or PortalClient()
        self._date_from = date_from
        self._date_to = date_to

    def fetch(self) -> Iterable[RawTender]:
        yield from self._fetch_for(self._search_string)

    def _fetch_for(self, search_string: str | None) -> Iterable[RawTender]:
        # 1. Получаем страницу результатов поиска контрактов
        search_html = self._client.get_contract_search(
            search_string=search_string,
            fz44=self._fz44,
            fz223=self._fz223,
            records=self._max_results,
            date_from=self._date_from,
            date_to=self._date_to,
        )
        if not search_html:
            logger.warning("EisContractsSearchSource: пустой ответ на запрос поиска контрактов")
            return

        reestr_numbers = parse_contract_search_results(search_html)
        logger.info(
            "EisContractsSearchSource: найдено %d реестровых номеров в выдаче",
            len(reestr_numbers),
        )

        # 2. Для каждого реестрового номера загружаем карточку и парсим
        for reestr_number in reestr_numbers[: self._max_results]:
            try:
                contract_html = self._client.get_contract_card(reestr_number)
                if not contract_html:
                    logger.warning(
                        "EisContractsSearchSource: нет HTML для контракта %s",
                        reestr_number,
                    )
                    continue

                source_url = self._client.contract_url(reestr_number)
                pc = parse_contract_card(contract_html, source_url=source_url)
                yield _contract_to_raw(pc, source_url=source_url)

            except Exception as exc:
                logger.error(
                    "EisContractsSearchSource: ошибка при обработке %s: %s",
                    reestr_number, exc, exc_info=True,
                )


class MultiSearchContractsSource(TenderSource):
    """Несколько поисков контрактов ЕИС — по одному на ключевое слово.

    Аналог MultiSearchNoticesSource для исторического потока (база исполнителей
    для /candidates). Запрос определяется словами пользователей; дедуп по номеру,
    один общий PortalClient.
    """

    name = "eis_contracts_search"

    def __init__(
        self,
        search_strings: list[str],
        fz44: bool = True,
        fz223: bool = False,
        max_results: int = 10,
        client: PortalClient | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> None:
        self._search_strings = search_strings
        self._fz44 = fz44
        self._fz223 = fz223
        self._max_results = max_results
        self._client = client or PortalClient()
        self._date_from = date_from
        self._date_to = date_to

    def fetch(self) -> Iterable[RawTender]:
        seen: set[str] = set()
        for s in self._search_strings:
            sub = EisContractsSearchSource(
                search_string=s,
                fz44=self._fz44,
                fz223=self._fz223,
                max_results=self._max_results,
                client=self._client,
                date_from=self._date_from,
                date_to=self._date_to,
            )
            for raw in sub.fetch():
                if raw.tender_number in seen:
                    continue
                seen.add(raw.tender_number)
                yield raw
