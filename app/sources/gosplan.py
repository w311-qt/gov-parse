"""Источник тендеров GosPlan (REST API поверх данных ЕИС): быстрее и надёжнее скрейпинга."""
from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Iterable

import httpx

from app.services.filters import region_matches
from app.sources.base import RawTender, TenderSource
from app.sources.eis.portal import PortalClient

logger = logging.getLogger(__name__)

_PAGE = 100          # максимум API на страницу
_MAX_SKIP = 1000     # максимум skip в API
_ATTEMPTS = 8        # попыток при 429 (лимит API общий на IP)
_RETRY_DEFAULT = 30  # пауза, если нет Retry-After
_RETRY_CAP = 60

# Названия совместимы с filters.region_matches (алиасы вроде ЯНАО, СПб).
REGIONS: dict[int, str] = {
    1: "Адыгея", 4: "Республика Алтай", 22: "Алтайский край", 28: "Амурская область",
    29: "Архангельская область", 30: "Астраханская область", 99: "Байконур",
    2: "Башкортостан", 31: "Белгородская область", 32: "Брянская область", 3: "Бурятия",
    33: "Владимирская область", 34: "Волгоградская область", 35: "Вологодская область",
    36: "Воронежская область", 5: "Дагестан", 93: "Донецкая Народная Республика",
    79: "Еврейская автономная область", 75: "Забайкальский край", 90: "Запорожская область",
    37: "Ивановская область", 6: "Ингушетия", 38: "Иркутская область",
    7: "Кабардино-Балкарская Республика", 39: "Калининградская область", 8: "Калмыкия",
    40: "Калужская область", 41: "Камчатский край", 9: "Карачаево-Черкесская Республика",
    10: "Карелия", 42: "Кемеровская область", 43: "Кировская область", 11: "Республика Коми",
    44: "Костромская область", 23: "Краснодарский край", 24: "Красноярский край",
    91: "Крым", 45: "Курганская область", 46: "Курская область", 47: "Ленинградская область",
    48: "Липецкая область", 94: "Луганская Народная Республика", 49: "Магаданская область",
    12: "Марий Эл", 13: "Мордовия", 77: "Москва", 50: "Московская область",
    51: "Мурманская область", 83: "Ненецкий автономный округ", 52: "Нижегородская область",
    53: "Новгородская область", 54: "Новосибирская область", 55: "Омская область",
    56: "Оренбургская область", 57: "Орловская область", 58: "Пензенская область",
    59: "Пермский край", 25: "Приморский край", 60: "Псковская область",
    61: "Ростовская область", 62: "Рязанская область", 63: "Самарская область",
    78: "Санкт-Петербург", 64: "Саратовская область", 14: "Саха (Якутия)",
    65: "Сахалинская область", 66: "Свердловская область", 92: "Севастополь",
    15: "Северная Осетия - Алания", 67: "Смоленская область", 26: "Ставропольский край",
    68: "Тамбовская область", 16: "Татарстан", 69: "Тверская область", 70: "Томская область",
    17: "Тыва", 71: "Тульская область", 72: "Тюменская область", 18: "Удмуртская Республика",
    73: "Ульяновская область", 27: "Хабаровский край", 19: "Хакасия",
    86: "Ханты-Мансийский автономный округ - Югра", 95: "Херсонская область",
    74: "Челябинская область", 20: "Чеченская Республика", 21: "Чувашская Республика",
    87: "Чукотский автономный округ", 89: "Ямало-Ненецкий автономный округ",
    76: "Ярославская область",
}

# "Подача заявок" должно совпадать с handlers._ACTIVE_STATUSES.
_STAGES = {1: "Подача заявок", 2: "Работа комиссии", 3: "Закупка завершена", 4: "Закупка отменена"}

_NOTICE_TYPES = {
    "epNotificationEF2020": "ea20", "epNotificationEZK2020": "zk20",
    "epNotificationEOK2020": "ok20", "epNotificationEZT2020": "ezt20",
}
_SEARCH_URL = "https://zakupki.gov.ru/epz/order/extendedsearch/results.html?searchString="


def region_codes(regions: list[str]) -> list[int]:
    """Коды регионов GosPlan, подходящие под пользовательские названия/алиасы."""
    return [code for code, name in REGIONS.items() if region_matches(name, regions)]


class GosPlanSource(TenderSource):
    """Извещения 44/223-ФЗ через GosPlan API.

    queries: [{"region": [коды]} | {"object_info": "слово"} | {}] — отдельный
    запрос на каждый элемент; дубли между запросами убираются по номеру.
    """

    name = "gosplan"

    def __init__(
        self,
        queries: list[dict],
        fz44: bool = True,
        fz223: bool = True,
        max_results: int = 300,
        date_from: str | None = None,
        base_url: str = "https://v2test.gosplan.info",
        api_key: str = "",
        client: httpx.Client | None = None,
    ) -> None:
        self._queries = queries
        self._laws = [law for law, on in (("44", fz44), ("223", fz223)) if on]
        self._max_results = max_results
        self._date_from = date_from
        self._base_url = base_url.rstrip("/")
        self._headers = {"apikey": api_key} if api_key else {}
        self._client = client or httpx.Client(timeout=30.0)

    def fetch(self) -> Iterable[RawTender]:
        seen: set[str] = set()
        for law in self._laws:
            for query in self._queries:
                try:
                    for item in self._items(law, query):
                        raw = self._to_raw(law, item)
                        if raw and raw.tender_number not in seen:
                            seen.add(raw.tender_number)
                            yield raw
                except Exception as exc:
                    logger.error("GosPlanSource: запрос %r (%s-ФЗ) не удался: %s", query, law, exc)

    def _items(self, law: str, query: dict) -> Iterable[dict]:
        params = dict(query)
        if self._date_from:
            params["published_after"] = self._date_from
        got = 0
        while got < self._max_results and got <= _MAX_SKIP:
            limit = min(_PAGE, self._max_results - got)
            page = self._get(f"/fz{law}/purchases", {**params, "limit": limit, "skip": got})
            yield from page
            got += limit
            if len(page) < limit:
                break

    def _get(self, path: str, params: dict) -> list:
        for attempt in range(_ATTEMPTS):
            resp = self._client.get(self._base_url + path, params=params, headers=self._headers)
            if resp.status_code != 429:
                resp.raise_for_status()
                return resp.json()
            try:
                wait = int(resp.headers.get("Retry-After", _RETRY_DEFAULT)) + 1
            except ValueError:
                wait = _RETRY_DEFAULT
            if attempt + 1 < _ATTEMPTS:
                time.sleep(min(wait, _RETRY_CAP))
        raise RuntimeError(f"лимит запросов GosPlan (429) после {_ATTEMPTS} попыток")

    @staticmethod
    def _to_raw(law: str, item: dict) -> RawTender | None:
        """Элемент API → RawTender; битый элемент пропускается, а не роняет страницу."""
        try:
            number = str(item["purchase_number"])
            inn = (item.get("owners") or [None])[0] if law == "44" else item.get("customer")
            price = item.get("max_price")
            published = item.get("published_at")
            notice = _NOTICE_TYPES.get(item.get("purchase_type"))
            return RawTender(
                tender_number=number,
                title=item.get("object_info") or "",
                region=REGIONS.get(item.get("region")),
                customer=f"ИНН {inn}" if inn else None,
                budget=float(price) if price is not None else None,
                status=_STAGES.get(item.get("stage")),
                publish_date=datetime.fromisoformat(published) if published else None,
                law=law,
                source_url=PortalClient.notice_url(notice, number) if notice else _SEARCH_URL + number,
            )
        except Exception as exc:
            logger.warning("GosPlanSource: пропущен элемент %r: %s", item, exc)
            return None
