"""FastAPI-приложение: операционные эндпоинты мониторинга тендеров."""
from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException

from app.db.session import get_session

app = FastAPI(title="Tender Intelligence Bot API", version="1.0")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/tenders")
def list_tenders(limit: int = 20) -> list[dict]:
    from app.db.models import Tender
    with get_session() as session:
        tenders = (
            session.query(Tender)
            .order_by(Tender.created_at.desc())
            .limit(limit)
            .all()
        )
        return [
            {
                "id": t.id,
                "number": t.tender_number,
                "title": t.title,
                "region": t.region,
                "budget": float(t.budget) if t.budget is not None else None,
                "category": t.category,
                "publish_date": t.publish_date.isoformat() if t.publish_date else None,
                "status": t.status,
            }
            for t in tenders
        ]


@app.get("/tenders/{tender_id}")
def get_tender(tender_id: int) -> dict[str, Any]:
    from app.db.models import Tender, TenderCandidate, Company
    with get_session() as session:
        tender = session.get(Tender, tender_id)
        if tender is None:
            raise HTTPException(status_code=404, detail="Тендер не найден")

        candidates = (
            session.query(TenderCandidate)
            .filter_by(tender_id=tender_id)
            .order_by(TenderCandidate.score.desc())
            .all()
        )
        company_ids = [c.company_id for c in candidates]
        companies = {
            c.id: c
            for c in session.query(Company).filter(Company.id.in_(company_ids))
        }

        return {
            "id": tender.id,
            "number": tender.tender_number,
            "title": tender.title,
            "description": tender.description,
            "region": tender.region,
            "customer": tender.customer,
            "budget": float(tender.budget) if tender.budget is not None else None,
            "category": tender.category,
            "law": tender.law,
            "source_url": tender.source_url,
            "publish_date": tender.publish_date.isoformat() if tender.publish_date else None,
            "status": tender.status,
            "candidates": [
                {
                    "company_id": tc.company_id,
                    "company_name": companies[tc.company_id].name if tc.company_id in companies else "?",
                    "score": tc.score,
                    "reason": tc.reason,
                }
                for tc in candidates
            ],
        }


@app.get("/companies/{inn}")
def get_company(inn: str) -> dict[str, Any]:
    from app.db.models import Company, Contact
    with get_session() as session:
        company = session.query(Company).filter_by(inn=inn).first()
        if company is None:
            raise HTTPException(status_code=404, detail="Компания не найдена")

        contacts = (
            session.query(Contact)
            .filter_by(company_id=company.id)
            .order_by(Contact.type, Contact.confidence_score.desc())
            .all()
        )
        return {
            "id": company.id,
            "name": company.name,
            "inn": company.inn,
            "ogrn": company.ogrn,
            "website": company.website,
            "address": company.address,
            "contacts": [
                {
                    "type": c.type,
                    "value": c.value,
                    "source": c.source,
                    "confidence": c.confidence_score,
                    "role": c.role,
                }
                for c in contacts
            ],
        }


@app.post("/ingest")
async def trigger_ingest() -> dict:
    from app.bot.notifier import NullNotifier
    from app.pipeline import run_pipeline

    results = await run_pipeline(notifier=NullNotifier())
    return {
        "tenders_processed": len(results),
        "total_candidates": sum(r.candidate_count for r in results),
        "total_contacts": sum(r.contacts_found for r in results),
    }
