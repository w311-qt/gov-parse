"""Тонкий клиент DaData для поиска компании по ИНН."""
from __future__ import annotations

import httpx

from app.config import settings
from app.logging_conf import get_logger

logger = get_logger(__name__)

_DADATA_URL = "https://suggestions.dadata.ru/suggestions/api/4_1/rs/findById/party"


class DaData:
    def __init__(
        self,
        token: str = settings.dadata_token,
        timeout: float = settings.http_timeout_seconds,
    ) -> None:
        self._token = token
        self._timeout = timeout

    def available(self) -> bool:
        """Проверяет наличие токена."""
        return bool(self._token)

    def find_by_inn(self, inn: str) -> dict | None:
        """POST /findById/party → первый suggestion или None при любой ошибке."""
        if not self.available():
            logger.debug("DaData: токен не задан, пропуск запроса")
            return None
        headers = {
            "Authorization": f"Token {self._token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        try:
            with httpx.Client(timeout=self._timeout) as client:
                resp = client.post(_DADATA_URL, headers=headers, json={"query": inn})
            resp.raise_for_status()
            data = resp.json()
            suggestions = data.get("suggestions") or []
            if not suggestions:
                logger.debug("DaData: пустой ответ для ИНН %s", inn)
                return None
            return suggestions[0]
        except Exception as exc:
            logger.warning("DaData find_by_inn(%s) error: %s", inn, exc)
            return None

    def parse(self, suggestion: dict) -> dict:
        """Из suggestion DaData извлекает поля компании и руководство."""
        data = suggestion.get("data") or {}
        name_block = data.get("name") or {}

        name = (
            suggestion.get("value")
            or name_block.get("short_with_opf")
            or name_block.get("full_with_opf")
            or ""
        )

        address_block = data.get("address") or {}
        address = address_block.get("value", "") or ""

        mgmt = data.get("management") or {}
        management: list[dict] = []
        if mgmt and mgmt.get("name"):
            management.append({
                "name": mgmt.get("name", "").strip(),
                "role": mgmt.get("post", "").strip(),
            })

        # Иногда DaData возвращает массив руководителей (расширенный ответ)
        managers = data.get("managers") or []
        for m in managers:
            if m.get("name"):
                management.append({
                    "name": m.get("name", "").strip(),
                    "role": m.get("post", "").strip(),
                })

        return {
            "name": name.strip(),
            "inn": (data.get("inn") or "").strip(),
            "ogrn": (data.get("ogrn") or "").strip(),
            "address": address.strip(),
            "management": management,
        }
