from abc import ABC, abstractmethod
from datetime import datetime
from typing import Iterable, Optional

from pydantic import BaseModel


class RawTender(BaseModel):
    """Сырые данные тендера из любого источника."""
    tender_number: str
    title: str
    description: Optional[str] = None
    region: Optional[str] = None
    customer: Optional[str] = None
    budget: Optional[float] = None
    status: Optional[str] = None
    publish_date: Optional[datetime] = None
    law: Optional[str] = None          # "44" / "223"
    source_url: Optional[str] = None
    category: Optional[str] = None

    # Историческая информация (для fixture-данных и этапа 4)
    winners: list[str] = []            # ИНН победителей
    participants: list[str] = []       # ИНН участников

    # Базовые данные компаний (для посева из фикстур)
    companies: list[dict] = []         # [{name, inn, ogrn, website, address}, ...]


class TenderSource(ABC):
    """Абстрактный источник тендеров."""

    name: str

    @abstractmethod
    def fetch(self) -> Iterable[RawTender]:
        """Возвращает итерируемый набор RawTender."""
        ...
