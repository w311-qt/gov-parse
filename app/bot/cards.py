"""Форматирование карточек тендера и компании в Telegram HTML."""
from __future__ import annotations

import html
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

if TYPE_CHECKING:
    from app.db.models import Company, Tender

_MAX_LEN = 4000          # Telegram limit 4096, оставляем запас
_DESC_LEN = 300          # Усечение описания


def _esc(text: str | None) -> str:
    """Экранирование HTML-спецсимволов."""
    return html.escape(str(text or ""), quote=False)


def _fmt_money(value) -> str:
    """Форматирование суммы: 1 250 000 ₽  (независимо от локали)."""
    if value is None:
        return "не указана"
    try:
        v = int(float(value))
        s = str(v)
        groups: list[str] = []
        while len(s) > 3:
            groups.append(s[-3:])
            s = s[:-3]
        groups.append(s)
        return " ".join(reversed(groups)) + " ₽"
    except (TypeError, ValueError):
        return str(value)


def _fmt_date(value) -> str:
    """Дата в виде ДД.ММ.ГГГГ; строку с ISO-датой тоже приводим к формату."""
    try:
        return value.strftime("%d.%m.%Y")
    except AttributeError:
        s = str(value)
        # ISO 'YYYY-MM-DD...' → 'DD.MM.YYYY'
        if len(s) >= 10 and s[4] == "-" and s[7] == "-":
            return f"{s[8:10]}.{s[5:7]}.{s[0:4]}"
        return s


def _truncate(text: str, max_len: int) -> str:
    if len(text) <= max_len:
        return text
    return text[:max_len].rstrip() + "…"


def render_tender_card(session: Session, tender: "Tender") -> str:
    """
    HTML-карточка тендера для Telegram (parse_mode=HTML).
    Включает номер, регион, заказчик, НМЦК, категория, описание,
    ссылку и топ-кандидатов с контактами.
    """
    from app.db.models import Contact, TenderCandidate

    lines: list[str] = [
        f"\U0001f4cb <b>{_esc(tender.tender_number)}</b>",
        f"<b>{_esc(tender.title)}</b>",
        "",
    ]

    if tender.region:
        lines.append(f"\U0001f5fa Регион: {_esc(tender.region)}")
    if tender.customer:
        lines.append(f"\U0001f3db Заказчик: {_esc(tender.customer)}")
    lines.append(f"\U0001f4b0 НМЦК: <b>{_fmt_money(tender.budget)}</b>")
    if tender.category:
        lines.append(f"\U0001f3f7 Категория: {_esc(tender.category)}")
    if tender.law:
        lines.append(f"⚖️ Закон: №{_esc(tender.law)}-ФЗ")
    if tender.publish_date:
        lines.append(f"\U0001f4c5 Опубликовано: {_fmt_date(tender.publish_date)}")

    if tender.description:
        desc = _truncate(tender.description, _DESC_LEN)
        lines.append(f"\n\U0001f4c4 {_esc(desc)}")

    if tender.source_url:
        lines.append(f'\n\U0001f517 <a href="{_esc(tender.source_url)}">Открыть на портале</a>')

    # Кандидаты
    candidates = (
        session.query(TenderCandidate)
        .filter_by(tender_id=tender.id)
        .order_by(TenderCandidate.score.desc())
        .limit(5)
        .all()
    )
    if candidates:
        lines.append("\n\U0001f3c6 <b>Вероятные исполнители:</b>")
        for i, tc in enumerate(candidates, 1):
            company = tc.company
            if not company:
                continue
            pct = int(tc.score * 100)
            reason_short = _truncate(tc.reason or "", 80)
            lines.append(f"\n{i}. <b>{_esc(company.name)}</b> — {pct}%")
            if reason_short:
                lines.append(f"   <i>{_esc(reason_short)}</i>")

            # Топ контактов (email, phone, telegram)
            contacts = (
                session.query(Contact)
                .filter_by(company_id=company.id)
                .filter(Contact.type.in_(["email", "phone", "telegram"]))
                .order_by(Contact.confidence_score.desc())
                .limit(3)
                .all()
            )
            for c in contacts:
                icon = {"email": "✉️", "phone": "\U0001f4de", "telegram": "\U0001f4ac"}.get(c.type, "•")
                lines.append(f"   {icon} {_esc(c.value)}")

    card = "\n".join(lines)
    return _truncate(card, _MAX_LEN)


def render_company_card(session: Session, company: "Company") -> str:
    """HTML-карточка компании для Telegram."""
    from app.db.models import Contact

    lines: list[str] = [
        f"\U0001f3e2 <b>{_esc(company.name)}</b>",
        "",
    ]
    if company.inn:
        lines.append(f"ИНН: <code>{_esc(company.inn)}</code>")
    if company.ogrn:
        lines.append(f"ОГРН: <code>{_esc(company.ogrn)}</code>")
    if company.website:
        lines.append(f'\U0001f310 <a href="{_esc(company.website)}">{_esc(company.website)}</a>')
    if company.address:
        lines.append(f"\U0001f4cd {_esc(company.address)}")

    # Контакты по типу
    contacts = (
        session.query(Contact)
        .filter_by(company_id=company.id)
        .order_by(Contact.type, Contact.confidence_score.desc())
        .all()
    )

    by_type: dict[str, list[Contact]] = {}
    for c in contacts:
        by_type.setdefault(c.type, []).append(c)

    type_icons = {
        "email": "✉️ Email",
        "phone": "\U0001f4de Телефон",
        "telegram": "\U0001f4ac Telegram",
        "vk": "\U0001f4d8 ВКонтакте",
        "person": "\U0001f464 Контактное лицо",
        "feedback_form": "\U0001f4dd Форма обратной связи",
        "whatsapp": "\U0001f4f1 WhatsApp",
    }
    for ctype, items in by_type.items():
        label = type_icons.get(ctype, f"• {ctype}")
        lines.append(f"\n<b>{label}:</b>")
        for c in items[:5]:
            conf = f" ({int(c.confidence_score * 100)}%)" if c.confidence_score < 1 else ""
            role_part = f" [{_esc(c.role)}]" if c.role else ""
            lines.append(f"  {_esc(c.value)}{role_part}{conf}")

    card = "\n".join(lines)
    return _truncate(card, _MAX_LEN)
