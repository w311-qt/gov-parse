"""Анализ тендеров: структурированная карточка и автокатегоризация."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.db.models import Tender
from app.services.categorize import classify


def analyze_tender(tender: Tender) -> dict:
    """Возвращает карточку тендера — структурированный словарь для бота."""
    return {
        "tender_number": tender.tender_number,
        "title": tender.title,
        "customer": tender.customer,
        "region": tender.region,
        "budget": float(tender.budget) if tender.budget is not None else None,
        "category": tender.category,
        "law": tender.law,
        "description": tender.description,
        "publish_date": tender.publish_date.isoformat() if tender.publish_date else None,
        "status": tender.status,
        "source_url": tender.source_url,
    }


def ensure_category(session: Session, tender: Tender) -> None:
    """Устанавливает категорию через classify, если она не задана."""
    if not tender.category:
        tender.category = classify(tender.title, tender.description)
