import json
import logging
from pathlib import Path
from typing import Iterable

from app.config import settings
from app.sources.base import RawTender, TenderSource

logger = logging.getLogger(__name__)


class FixtureSource(TenderSource):
    """Источник тендеров из JSON-файлов (для тестов и демо)."""

    name = "fixture"

    def __init__(self, fixtures_dir: str | None = None) -> None:
        self._dir = Path(fixtures_dir or settings.fixtures_dir) / "tenders"

    def fetch(self) -> Iterable[RawTender]:
        if not self._dir.exists():
            logger.warning("Директория фикстур не найдена: %s", self._dir)
            return

        for path in sorted(self._dir.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:
                logger.error("Ошибка чтения фикстуры %s: %s", path.name, exc)
                continue

            records = data if isinstance(data, list) else [data]
            for raw in records:
                try:
                    yield RawTender.model_validate(raw)
                except Exception as exc:
                    logger.error("Невалидная запись в %s: %s", path.name, exc)
