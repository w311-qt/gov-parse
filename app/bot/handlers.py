"""Обработчики команд Telegram-бота (aiogram v3)."""
from __future__ import annotations

import asyncio
import logging
from datetime import date

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from app.bot import cards, roles
from app import prefs
from app.db.session import get_session
from app.pipeline import run_backfill_sync

logger = logging.getLogger(__name__)
router = Router()

_HELP_TEXT = """
<b>Tender Intelligence Bot</b> — команды:

/new — последние 10 тендеров
/today — тендеры за сегодня
/tender &lt;id|номер&gt; — карточка тендера
/company &lt;ИНН&gt; — карточка компании
/regions [Регион1, Регион2] — просмотр/изменение фильтра регионов
/keywords [слово1, слово2] — просмотр/изменение ключевых слов
/status — состояние системы (счётчики, фильтры, источник)
/backfill &lt;запрос&gt; — ретроспективный ингест контрактов (только admin)
/candidates &lt;id|номер&gt; — вероятные исполнители тендера
/contacts &lt;ИНН&gt; — контакты компании по ИНН
/help — это сообщение
""".strip()


@router.message(Command("start", "help"))
async def cmd_help(message: Message) -> None:
    await message.answer(_HELP_TEXT)


@router.message(Command("new"))
async def cmd_new(message: Message) -> None:
    from app.db.models import Tender
    with get_session() as session:
        tenders = (
            session.query(Tender)
            .order_by(Tender.created_at.desc())
            .limit(10)
            .all()
        )
        if not tenders:
            await message.answer("Тендеры не найдены.")
            return
        for tender in tenders:
            card = cards.render_tender_card(session, tender)
            await message.answer(card, disable_web_page_preview=True)


@router.message(Command("today"))
async def cmd_today(message: Message) -> None:
    from app.db.models import Tender
    from sqlalchemy import cast, Date
    today = date.today()
    with get_session() as session:
        tenders = (
            session.query(Tender)
            .filter(cast(Tender.publish_date, Date) == today)
            .order_by(Tender.created_at.desc())
            .all()
        )
        if not tenders:
            await message.answer(f"Тендеров за {today.strftime('%d.%m.%Y')} не найдено.")
            return
        for tender in tenders:
            card = cards.render_tender_card(session, tender)
            await message.answer(card, disable_web_page_preview=True)


@router.message(Command("tender"))
async def cmd_tender(message: Message) -> None:
    from app.db.models import Tender
    args = (message.text or "").split(maxsplit=1)
    if len(args) < 2 or not args[1].strip():
        await message.answer("Использование: /tender &lt;id или номер&gt;")
        return
    query = args[1].strip()
    with get_session() as session:
        # Пробуем числовой id
        tender = None
        if query.isdigit():
            tender = session.get(Tender, int(query))
        if tender is None:
            tender = session.query(Tender).filter_by(tender_number=query).first()
        if tender is None:
            await message.answer(f"Тендер <code>{query}</code> не найден.")
            return
        card = cards.render_tender_card(session, tender)
        await message.answer(card, disable_web_page_preview=True)


@router.message(Command("company"))
async def cmd_company(message: Message) -> None:
    from app.db.models import Company
    args = (message.text or "").split(maxsplit=1)
    if len(args) < 2 or not args[1].strip():
        await message.answer("Использование: /company &lt;ИНН&gt;")
        return
    inn = args[1].strip()
    with get_session() as session:
        company = session.query(Company).filter_by(inn=inn).first()
        if company is None:
            await message.answer(f"Компания с ИНН <code>{inn}</code> не найдена.")
            return
        card = cards.render_company_card(session, company)
        await message.answer(card, disable_web_page_preview=True)


@router.message(Command("regions"))
async def cmd_regions(message: Message) -> None:
    args = (message.text or "").split(maxsplit=1)
    if len(args) < 2 or not args[1].strip():
        current = prefs.get_regions()
        text = ", ".join(current) if current else "(без фильтра — все регионы)"
        await message.answer(
            f"🗺 Текущий фильтр регионов:\n{text}\n\n"
            "Поддерживаются алиасы: СПб, ЯНАО, ХМАО, Якутия, Подмосковье и др."
        )
        return
    uid = message.from_user.id if message.from_user else 0
    if not roles.is_admin(uid):
        current = prefs.get_regions()
        text = ", ".join(current) if current else "(без фильтра)"
        await message.answer(
            f"🗺 Текущий фильтр регионов:\n{text}\n\n"
            "Изменение доступно только администраторам."
        )
        return
    new_regions = [r.strip() for r in args[1].split(",") if r.strip()]
    prefs.set_regions(new_regions)
    await message.answer(
        f"✅ Фильтр регионов обновлён:\n{', '.join(new_regions) or '(сброшен)'}"
    )


@router.message(Command("keywords"))
async def cmd_keywords(message: Message) -> None:
    args = (message.text or "").split(maxsplit=1)
    if len(args) < 2 or not args[1].strip():
        current = prefs.get_keywords()
        text = ", ".join(current) if current else "(без фильтра — все ключевые слова)"
        await message.answer(
            f"🔍 Текущие ключевые слова:\n{text}\n\n"
            "Совпадение по основе слова (кровля → кровли, ремонт → ремонтные). "
            "Достаточно совпасть любому слову из списка (OR)."
        )
        return
    uid = message.from_user.id if message.from_user else 0
    if not roles.is_admin(uid):
        current = prefs.get_keywords()
        text = ", ".join(current) if current else "(без фильтра)"
        await message.answer(
            f"🔍 Текущие ключевые слова:\n{text}\n\n"
            "Изменение доступно только администраторами."
        )
        return
    new_kw = [k.strip() for k in args[1].split(",") if k.strip()]
    prefs.set_keywords(new_kw)
    await message.answer(
        f"✅ Ключевые слова обновлены:\n{', '.join(new_kw) or '(сброшены)'}"
    )


@router.message(Command("status"))
async def cmd_status(message: Message) -> None:
    """Снимок состояния системы: счётчики, фильтры, источник, время последних запусков."""
    from app.db.models import Tender, Company, Contact, TenderParticipation
    from app.config import settings
    from app import prefs as _prefs
    from app import runtime_state

    with get_session() as session:
        tenders_count = session.query(Tender).count()
        companies_count = session.query(Company).count()
        contacts_count = session.query(Contact).count()
        winner_parts = (
            session.query(TenderParticipation)
            .filter(TenderParticipation.is_winner == True)  # noqa: E712
            .count()
        )
        # Уникальные компании-победители
        from sqlalchemy import func, distinct
        winner_companies = session.query(
            func.count(distinct(TenderParticipation.company_id))
        ).filter(TenderParticipation.is_winner == True).scalar() or 0  # noqa: E712

    regions = _prefs.get_regions()
    keywords = _prefs.get_keywords()
    regions_str = ", ".join(regions) if regions else "(все регионы)"
    keywords_str = ", ".join(keywords) if keywords else "(все ключевые слова)"

    last_monitor = runtime_state.get_last_monitor()
    last_history = runtime_state.get_last_history()
    fmt_dt = lambda dt: dt.strftime("%d.%m.%Y %H:%M:%S") if dt else "—"  # noqa: E731

    lines = [
        "<b>📊 Состояние системы</b>",
        "",
        "<b>База данных:</b>",
        f"  Тендеры: <b>{tenders_count}</b>",
        f"  Компании: <b>{companies_count}</b>",
        f"  Контакты: <b>{contacts_count}</b>",
        f"  Победы (participations): <b>{winner_parts}</b>",
        f"  Уникальных победителей: <b>{winner_companies}</b>",
        "",
        "<b>Фильтры:</b>",
        f"  Регионы: {regions_str}",
        f"  Ключевые слова: {keywords_str}",
        "",
        "<b>Источник:</b>",
        f"  source: <code>{settings.source}</code>",
        f"  history_enabled: <code>{settings.history_enabled}</code>",
        f"  history_interval: <code>{settings.history_interval_seconds}s</code>",
        "",
        "<b>Последние запуски:</b>",
        f"  Монитор: {fmt_dt(last_monitor)}",
        f"  История: {fmt_dt(last_history)}",
    ]
    await message.answer("\n".join(lines))


@router.message(Command("backfill"))
async def cmd_backfill(message: Message) -> None:
    """Ретроспективный ингест контрактов по ключевым словам (только admin)."""
    from app.config import settings

    uid = message.from_user.id if message.from_user else 0
    if not roles.is_admin(uid):
        await message.answer("⛔ Команда доступна только администраторам.")
        return

    args = (message.text or "").split(maxsplit=1)
    if len(args) < 2 or not args[1].strip():
        await message.answer(
            "Использование: /backfill &lt;ключевые слова&gt;\n"
            "Пример: /backfill поставка оборудования"
        )
        return

    q = args[1].strip()
    await message.answer(f"⏳ Запускаю backfill по «{q}»…")

    try:
        summary = await asyncio.to_thread(
            run_backfill_sync,
            search_string=q,
            max_results=settings.history_max_results,
        )
        await message.answer(
            f"✅ Backfill завершён по «{q}»:\n"
            f"  Новых: <b>{summary.new}</b>\n"
            f"  Дублей: <b>{summary.duplicates}</b>\n"
            f"  Отфильтровано: <b>{summary.filtered}</b>\n"
            f"  Ошибок: <b>{summary.errors}</b>"
        )
    except Exception as exc:
        logger.exception("Ошибка backfill: %s", exc)
        await message.answer(f"❌ Ошибка backfill: {exc}")


@router.message(Command("candidates"))
async def cmd_candidates(message: Message) -> None:
    """Вероятные исполнители тендера по id или номеру."""
    from app.db.models import Tender, TenderCandidate, Contact
    from app.services.intelligence import build_candidates
    from app.bot.cards import _esc

    args = (message.text or "").split(maxsplit=1)
    if len(args) < 2 or not args[1].strip():
        await message.answer("Использование: /candidates &lt;id или номер тендера&gt;")
        return

    query = args[1].strip()
    with get_session() as session:
        tender = None
        if query.isdigit():
            tender = session.get(Tender, int(query))
        if tender is None:
            tender = session.query(Tender).filter_by(tender_number=query).first()
        if tender is None:
            await message.answer(f"Тендер <code>{_esc(query)}</code> не найден.")
            return

        # Берём сохранённые кандидаты или считаем на лету
        candidates = (
            session.query(TenderCandidate)
            .filter_by(tender_id=tender.id)
            .order_by(TenderCandidate.score.desc())
            .all()
        )
        if not candidates:
            candidates = build_candidates(session, tender, top_n=5)

        if not candidates:
            await message.answer(
                f"Кандидаты для тендера <code>{_esc(tender.tender_number)}</code> не найдены."
            )
            return

        lines = [
            f"🏆 <b>Кандидаты для тендера {_esc(tender.tender_number)}</b>",
            f"<i>{_esc(tender.title)}</i>",
            "",
        ]
        for i, tc in enumerate(candidates, 1):
            company = tc.company
            if not company:
                continue
            inn_str = f" ИНН <code>{_esc(company.inn)}</code>" if company.inn else ""
            lines.append(
                f"{i}. <b>{_esc(company.name)}</b>{inn_str} — score: <b>{tc.score:.2f}</b>"
            )
            if tc.reason:
                lines.append(f"   <i>{_esc(tc.reason)}</i>")

            contacts = (
                session.query(Contact)
                .filter_by(company_id=company.id)
                .order_by(Contact.confidence_score.desc())
                .limit(3)
                .all()
            )
            if contacts:
                for c in contacts:
                    icon = {"email": "✉️", "phone": "📞", "telegram": "💬"}.get(c.type, "•")
                    lines.append(f"   {icon} {_esc(c.value)}")
            else:
                lines.append("   контактов нет")
            lines.append("")

        text = "\n".join(lines).strip()
        # Чанкинг при превышении лимита
        if len(text) > 4000:
            text = text[:3997] + "…"
        await message.answer(text)


@router.message(Command("contacts"))
async def cmd_contacts(message: Message) -> None:
    """Контакты компании по ИНН."""
    from app.db.models import Company

    args = (message.text or "").split(maxsplit=1)
    if len(args) < 2 or not args[1].strip():
        await message.answer("Использование: /contacts &lt;ИНН&gt;")
        return

    inn = args[1].strip()
    with get_session() as session:
        company = session.query(Company).filter_by(inn=inn).first()
        if company is None:
            await message.answer(f"Компания с ИНН <code>{inn}</code> не найдена.")
            return
        # render_company_card уже включает полный список контактов
        card = cards.render_company_card(session, company)
        await message.answer(card, disable_web_page_preview=True)
