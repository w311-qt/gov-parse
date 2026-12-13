"""Обработчики команд Telegram-бота (aiogram v3)."""
from __future__ import annotations

import asyncio
import logging
from datetime import date

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import KeyboardButton, Message, ReplyKeyboardMarkup

from app.bot import cards, roles
from app import prefs
from app.db.session import get_session
from app.pipeline import run_backfill_sync
from app.services.filters import matches_profiles

logger = logging.getLogger(__name__)
router = Router()


def _uid(message: Message) -> int:
    """ID пользователя из сообщения."""
    return message.from_user.id if message.from_user else 0


def _filter_for_user(tenders: list, user_id: int) -> list:
    """Оставляет тендеры, подходящие под личные наборы пользователя.

    Пустые наборы (фильтр не настроен) → показываем всё.
    """
    profiles = prefs.get_user_profiles(user_id)
    if not profiles:
        return list(tenders)
    return [t for t in tenders if matches_profiles(t, profiles)]


# Статусы «активных» тендеров — те, на которые ещё можно подать заявку.
# Лента пользователя (/new, /today, /digest) показывает только их; исторические
# контракты (статус «Исполнение», «завершено» и т.п.) остаются в БД лишь для
# базы исполнителей (/candidates) и в ленту не попадают.
_ACTIVE_STATUSES = ("Подача заявок", "active")


def _active(query):
    """Сужает запрос тендеров до активных (приём заявок)."""
    from app.db.models import Tender
    return query.filter(Tender.status.in_(_ACTIVE_STATUSES))


def _completed(query):
    """Сужает запрос до завершённых/исторических процедур (не активных).

    Это контракты и закупки в исполнении/завершённые — их отдаёт лента /done.
    """
    from app.db.models import Tender
    return query.filter(Tender.status.isnot(None)).filter(
        Tender.status.notin_(_ACTIVE_STATUSES)
    )

# --- Тексты кнопок главного меню (reply-клавиатура) ---
BTN_DIGEST = "🔔 Новое"
BTN_NEW = "🆕 Последние"
BTN_TODAY = "📅 Сегодня"
BTN_DONE = "✅ Завершённые"
BTN_FILTERS = "🎛 Фильтры"
BTN_GUIDE = "📖 Инструкция"
BTN_STATUS = "📊 Статус"
BTN_HELP = "❓ Помощь"


def main_menu_kb() -> ReplyKeyboardMarkup:
    """Постоянная клавиатура снизу — основные действия в один тап."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_DIGEST), KeyboardButton(text=BTN_NEW)],
            [KeyboardButton(text=BTN_TODAY), KeyboardButton(text=BTN_DONE)],
            [KeyboardButton(text=BTN_FILTERS), KeyboardButton(text=BTN_GUIDE)],
            [KeyboardButton(text=BTN_STATUS), KeyboardButton(text=BTN_HELP)],
        ],
        resize_keyboard=True,
        input_field_placeholder="Выберите действие или введите команду…",
    )


_WELCOME_TEXT = """
👋 <b>Бот мониторинга госзакупок</b>

Я слежу за тендерами на zakupki.gov.ru (44/223-ФЗ), отбираю нужные по вашим
фильтрам и помогаю найти исполнителей и их контакты.

<b>С чего начать — 3 шага:</b>
1️⃣ Нажмите «🎛 Фильтры» и задайте регион + ключевые слова
   (например: регион «Москва», слова «кровля, ремонт»).
2️⃣ Нажмите «🔔 Новое» — покажу тендеры, появившиеся с прошлого раза.
3️⃣ Нашли интересный — команда <code>/candidates id</code> подскажет вероятных
   исполнителей, а <code>/contacts ИНН</code> — их контакты.

Кнопки меню внизу 👇 Пошаговый разбор — «📖 Инструкция», список команд — «❓ Помощь».
""".strip()

_HELP_TEXT = """
<b>📖 Справка по командам</b>

<b>Просмотр тендеров</b>
/digest — новые активные с вашего прошлого запроса ⭐
/new — последние 10
/today — за сегодня
/done — завершённые/исторические процедуры (новые с прошлого раза)
/tender &lt;id|номер&gt; — карточка одного тендера

<b>Фильтры (что показывать)</b>
/filters — наборы «регион + слова + закон» кнопками ⭐
/regions [Регион1, Регион2] — быстрая правка регионов
/keywords [слово1, слово2] — быстрая правка ключевых слов

<b>Исполнители и контакты</b>
/candidates &lt;id|номер&gt; — вероятные исполнители тендера
/company &lt;ИНН&gt; — карточка компании
/contacts &lt;ИНН&gt; — контакты компании

<b>Прочее</b>
/guide — пошаговая инструкция по использованию ⭐
/status — состояние системы и фильтров
/menu — показать кнопки меню
/help — эта справка

<i>Подсказки по алиасам регионов: СПб, ЯНАО, ХМАО, Якутия, Подмосковье.
Ключевые слова ищутся по основе: «кровля» найдёт «кровли», «кровельный».</i>
""".strip()


@router.message(Command("start"))
async def cmd_start(message: Message) -> None:
    await message.answer(_WELCOME_TEXT, reply_markup=main_menu_kb())


@router.message(Command("menu"))
async def cmd_menu(message: Message) -> None:
    await message.answer("Главное меню 👇", reply_markup=main_menu_kb())


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(_HELP_TEXT, reply_markup=main_menu_kb())


# --- Пошаговая инструкция прямо в чате (для пользователей бота) ---
_GUIDE_MESSAGES = [
    """
📖 <b>Как пользоваться ботом — пошагово</b>

Я слежу за тендерами на zakupki.gov.ru (44/223-ФЗ), отбираю нужные по вашим
фильтрам и помогаю найти исполнителей и их контакты. Управление — кнопками
внизу 👇 Ничего устанавливать не нужно.
""".strip(),
    """
<b>Шаг 1. Настройте фильтры</b> 🎛

Фильтр говорит боту, что вам интересно. Без фильтра приходит всё подряд.
Фильтры — это «наборы»: каждый = <i>регион + ключевые слова + закон</i>.
Тендер показывается, если совпал хотя бы с одним набором.

Как создать:
1. Нажмите «🎛 Фильтры».
2. «➕ Добавить набор» → пришлите название (например «Москва кровля»).
3. Откройте набор и задайте:
   • 🗺 <b>Регионы</b> — через запятую (пусто = все). Понимает сокращения: СПб, ЯНАО, ХМАО, Якутия, Подмосковье.
   • 🔍 <b>Слова</b> — через запятую (пусто = любые). Ищутся по основе: «кровля» найдёт «кровли», «кровельный».
   • 📑 <b>Закон</b> — кнопкой: любой → 44-ФЗ → 223-ФЗ.

💡 Несколько направлений — заведите несколько наборов
(«Москва → кровля» и «СПб → оборудование» не будут смешиваться).
""".strip(),
    """
<b>Шаг 2. Смотрите тендеры</b> 🔔

• «🔔 Новое» (<code>/digest</code>) — главный режим: показывает только то, что
  появилось <b>с вашего прошлого захода</b>. Нажали ещё раз — «новых нет».
• «🆕 Последние» (<code>/new</code>) — последние 10 в базе.
• «📅 Сегодня» (<code>/today</code>) — опубликованные сегодня.
• <code>/tender id</code> — карточка конкретного тендера.

⏱ Новые тендеры с портала подкачиваются автоматически каждые несколько минут —
вам достаточно периодически нажимать «🔔 Новое».
""".strip(),
    """
<b>Шаг 3. Исполнители и контакты</b> 🏆

Нашли интересный тендер — узнайте, кто может его выполнить:
• <code>/candidates id</code> — вероятные исполнители (по истории похожих контрактов),
  сразу с контактами.
• <code>/company ИНН</code> — карточка компании.
• <code>/contacts ИНН</code> — телефоны, почты, мессенджеры.

Пример: тендер <code>id 58</code> → <code>/candidates 58</code> → берёте ИНН →
<code>/contacts 7701234567</code>.

❓ Не приходит ничего в «🔔 Новое»? Откройте «📊 Статус» — проверьте фильтры.
Полный список команд — «❓ Помощь».
""".strip(),
]


@router.message(Command("guide"))
async def cmd_guide(message: Message) -> None:
    for i, text in enumerate(_GUIDE_MESSAGES):
        # клавиатуру прикрепляем к последнему сообщению
        kb = main_menu_kb() if i == len(_GUIDE_MESSAGES) - 1 else None
        await message.answer(text, reply_markup=kb, disable_web_page_preview=True)


@router.message(Command("new"))
async def cmd_new(message: Message) -> None:
    from app.db.models import Tender
    uid = _uid(message)
    with get_session() as session:
        # Берём широкое окно последних и фильтруем под личные наборы пользователя.
        recent = (
            _active(session.query(Tender))
            .order_by(Tender.created_at.desc())
            .limit(300)
            .all()
        )
        tenders = _filter_for_user(recent, uid)[:10]
        if not tenders:
            await message.answer(
                "По вашим фильтрам ничего нет. Настроить — «🎛 Фильтры» (/filters)."
            )
            return
        for tender in tenders:
            card = cards.render_tender_card(session, tender)
            await message.answer(card, disable_web_page_preview=True)


@router.message(Command("today"))
async def cmd_today(message: Message) -> None:
    from app.db.models import Tender
    from sqlalchemy import cast, Date
    today = date.today()
    uid = _uid(message)
    with get_session() as session:
        recent = (
            _active(session.query(Tender))
            .filter(cast(Tender.publish_date, Date) == today)
            .order_by(Tender.created_at.desc())
            .all()
        )
        tenders = _filter_for_user(recent, uid)
        if not tenders:
            await message.answer(
                f"За {today.strftime('%d.%m.%Y')} по вашим фильтрам ничего нет."
            )
            return
        for tender in tenders:
            card = cards.render_tender_card(session, tender)
            await message.answer(card, disable_web_page_preview=True)


_DIGEST_LIMIT = 15  # максимум карточек за один /digest, чтобы не залить чат


async def _run_feed(message: Message, *, kind: str, narrow, cmd: str,
                    label: str, empty_first: str) -> None:
    """Лента «новое с прошлого захода» поверх собственной отметки (kind).

    narrow — функция сужения запроса (например _active или _completed).
    """
    from app.db.models import Tender
    from app import digest_state

    chat_id = message.chat.id
    uid = _uid(message)
    last_seen = digest_state.get_last_seen(chat_id, kind)

    with get_session() as session:
        candidates = (
            narrow(session.query(Tender))
            .filter(Tender.id > last_seen)
            .order_by(Tender.id.asc())
            .all()
        )
        matched = _filter_for_user(candidates, uid)

        if not matched:
            # Сдвигаем отметку за все просмотренные, чтобы не пересматривать.
            if candidates:
                digest_state.set_last_seen(chat_id, candidates[-1].id, kind)
            await message.answer(
                f"✅ Новых {label} по вашим фильтрам нет.\n"
                "Фильтры — «🎛 Фильтры» (/filters)."
                if last_seen else empty_first
            )
            return

        shown = matched[:_DIGEST_LIMIT]
        for tender in shown:
            card = cards.render_tender_card(session, tender)
            await message.answer(card, disable_web_page_preview=True)

        digest_state.set_last_seen(chat_id, shown[-1].id, kind)

    remaining = len(matched) - len(shown)
    if remaining > 0:
        await message.answer(f"… и ещё {remaining}. Повторите /{cmd}, чтобы продолжить.")


@router.message(Command("digest"))
async def cmd_digest(message: Message) -> None:
    """Активные тендеры, появившиеся после прошлого /digest этого пользователя."""
    await _run_feed(
        message,
        kind="",  # пустой kind = старая схема отметки (совместимость)
        narrow=_active,
        cmd="digest",
        label="тендеров",
        empty_first="Пока нечего показать. Тендеры появятся после первого сбора (/status).",
    )


@router.message(Command("done"))
async def cmd_done(message: Message) -> None:
    """Завершённые/исторические процедуры, новые с прошлого /done пользователя."""
    await _run_feed(
        message,
        kind="done",
        narrow=_completed,
        cmd="done",
        label="завершённых процедур",
        empty_first=(
            "Пока нет завершённых процедур по вашим фильтрам.\n"
            "Они появляются после сбора истории контрактов (/status)."
        ),
    )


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


def _set_first_profile_field(user_id: int, field: str, values: list[str]) -> None:
    """Быстрая правка поля первого набора пользователя (создаёт набор при отсутствии)."""
    profiles = prefs.get_user_profiles(user_id)
    if not profiles:
        prefs.add_profile(user_id, "Основной", **{field: values})
    else:
        prefs.update_profile(user_id, 0, **{field: values})


@router.message(Command("regions"))
async def cmd_regions(message: Message) -> None:
    uid = _uid(message)
    args = (message.text or "").split(maxsplit=1)
    if len(args) < 2 or not args[1].strip():
        profiles = prefs.get_user_profiles(uid)
        current = profiles[0]["regions"] if profiles else []
        text = ", ".join(current) if current else "(без фильтра — все регионы)"
        await message.answer(
            f"🗺 Регионы вашего первого набора:\n{text}\n\n"
            "Поддерживаются алиасы: СПб, ЯНАО, ХМАО, Якутия, Подмосковье и др.\n"
            "Несколько наборов «регион+слова» — через /filters."
        )
        return
    new_regions = [r.strip() for r in args[1].split(",") if r.strip()]
    _set_first_profile_field(uid, "regions", new_regions)
    await message.answer(
        f"✅ Ваш фильтр регионов обновлён:\n{', '.join(new_regions) or '(сброшен)'}"
    )


@router.message(Command("keywords"))
async def cmd_keywords(message: Message) -> None:
    uid = _uid(message)
    args = (message.text or "").split(maxsplit=1)
    if len(args) < 2 or not args[1].strip():
        profiles = prefs.get_user_profiles(uid)
        current = profiles[0]["keywords"] if profiles else []
        text = ", ".join(current) if current else "(без фильтра — все ключевые слова)"
        await message.answer(
            f"🔍 Ключевые слова вашего первого набора:\n{text}\n\n"
            "Совпадение по основе слова (кровля → кровли, ремонт → ремонтные). "
            "Достаточно совпасть любому слову из списка (OR).\n"
            "Несколько наборов «регион+слова» — через /filters."
        )
        return
    new_kw = [k.strip() for k in args[1].split(",") if k.strip()]
    _set_first_profile_field(uid, "keywords", new_kw)
    await message.answer(
        f"✅ Ваши ключевые слова обновлены:\n{', '.join(new_kw) or '(сброшены)'}"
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

    profiles = _prefs.get_user_profiles(_uid(message))
    _law_lbl = {None: "любой", "44": "44-ФЗ", "223": "223-ФЗ"}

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
        "<b>Ваши фильтры:</b>",
    ]
    if profiles:
        for i, p in enumerate(profiles, 1):
            r = ", ".join(p["regions"]) or "все регионы"
            k = ", ".join(p["keywords"]) or "любые слова"
            lines.append(f"  {i}. {p['name']}: 🗺 {r} | 🔍 {k} | 📑 {_law_lbl[p.get('law')]}")
    else:
        lines.append("  (нет наборов — показываются все тендеры)")
    lines += [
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


# ---------------------------------------------------------------------------
# Кнопки главного меню (reply-клавиатура) → делегируют в команды
# ---------------------------------------------------------------------------

@router.message(F.text == BTN_DIGEST)
async def btn_digest(message: Message) -> None:
    await cmd_digest(message)


@router.message(F.text == BTN_NEW)
async def btn_new(message: Message) -> None:
    await cmd_new(message)


@router.message(F.text == BTN_TODAY)
async def btn_today(message: Message) -> None:
    await cmd_today(message)


@router.message(F.text == BTN_DONE)
async def btn_done(message: Message) -> None:
    await cmd_done(message)


@router.message(F.text == BTN_STATUS)
async def btn_status(message: Message) -> None:
    await cmd_status(message)


@router.message(F.text == BTN_HELP)
async def btn_help(message: Message) -> None:
    await cmd_help(message)


@router.message(F.text == BTN_GUIDE)
async def btn_guide(message: Message) -> None:
    await cmd_guide(message)


@router.message(F.text == BTN_FILTERS)
async def btn_filters(message: Message) -> None:
    from app.bot import filters_ui
    await filters_ui.cmd_filters(message)
