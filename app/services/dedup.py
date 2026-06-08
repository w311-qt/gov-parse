"""Проверка дубликатов тендеров по номеру."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.db.models import Tender


def find_tender(session: Session, tender_number: str) -> Tender | None:
    return session.query(Tender).filter(Tender.tender_number == tender_number).first()


def is_duplicate(session: Session, tender_number: str) -> bool:
    return find_tender(session, tender_number) is not None
