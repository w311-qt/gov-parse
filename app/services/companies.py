"""Создание/обновление компаний в БД (upsert по ИНН)."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.db.models import Company, Contact
from app.services.normalize import normalize_inn


def upsert_company(session: Session, data: dict) -> Company | None:
    """
    Ищет компанию по нормализованному ИНН (если есть), обновляет пустые поля.
    Если ИНН нет — ищет по точному имени перед вставкой (дедупликация по названию).
    Возвращает None, если нет ни имени, ни ИНН.
    """
    inn = normalize_inn(data.get("inn"))
    name: str | None = (data.get("name") or "").strip() or None

    if not inn and not name:
        return None

    company: Company | None = None

    if inn:
        company = session.query(Company).filter(Company.inn == inn).first()

    # Если ИНН не дал совпадения и имя есть — ищем по точному имени
    if company is None and name and not inn:
        company = session.query(Company).filter(Company.name == name).first()

    if company is None:
        company = Company(
            name=name or inn,  # имя обязательно в модели
            inn=inn,
        )
        session.add(company)

    # Обновляем только пустые поля
    if name and not company.name:
        company.name = name
    elif name:
        company.name = name  # всегда обновляем имя из свежих данных

    for field in ("ogrn", "website", "address"):
        val = (data.get(field) or "").strip() or None
        if val and not getattr(company, field):
            setattr(company, field, val)

    session.flush()
    return company


def add_contacts(
    session: Session,
    company: Company,
    contacts: list[dict],
    source: str = "eis_contract",
) -> None:
    """
    Добавляет контакты компании, дедуплицируя по (company_id, type, value).
    contacts: [{"type": "phone"|"email"|..., "value": "...", "source": "...optional"}, ...]
    Если контакт содержит ключ "source", он переопределяет аргумент source.
    """
    for c in contacts:
        ctype = (c.get("type") or "").strip()
        cvalue = (c.get("value") or "").strip()
        if not ctype or not cvalue:
            continue
        csource = (c.get("source") or "").strip() or source
        exists = session.query(Contact).filter_by(
            company_id=company.id,
            type=ctype,
            value=cvalue,
        ).first()
        if exists:
            continue
        session.add(Contact(
            company_id=company.id,
            type=ctype,
            value=cvalue,
            source=csource,
            confidence_score=0.8,
            verified=True,
        ))
        session.flush()  # делаем видимым для последующих запросов дедупа
