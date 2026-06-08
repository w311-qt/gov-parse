"""Integration tests for new bot handlers: /status, /backfill, /candidates, /contacts."""
from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.db.models import Company, Contact, Tender, TenderCandidate, TenderParticipation


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_message(text: str, user_id: int = 42) -> MagicMock:
    """Создаёт фиктивный aiogram Message с async answer()."""
    msg = MagicMock()
    msg.text = text
    msg.from_user = MagicMock()
    msg.from_user.id = user_id
    msg.answer = AsyncMock()
    return msg


def _session_ctx(session):
    """Возвращает contextmanager, подставляющий переданную session."""
    @contextmanager
    def _inner():
        yield session
    return _inner


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def seeded(db):
    """
    Базовый набор данных:
    - Tender T-STATUS-001
    - Company с ИНН 7700000001, контакт email + phone
    - TenderParticipation (is_winner=True) для этой компании
    - TenderCandidate для этого тендера
    """
    company = Company(name="ООО Тест-Кандидат", inn="7700000001")
    db.add(company)
    db.flush()

    contact_email = Contact(
        company_id=company.id,
        type="email",
        value="test@example.com",
        source="site",
        confidence_score=0.9,
    )
    contact_phone = Contact(
        company_id=company.id,
        type="phone",
        value="+79001234567",
        source="site",
        confidence_score=0.8,
    )
    db.add_all([contact_email, contact_phone])

    tender = Tender(
        tender_number="T-STATUS-001",
        title="Тестовый тендер для статуса",
        region="Москва",
        budget=1_000_000,
        status="active",
    )
    db.add(tender)
    db.flush()

    participation = TenderParticipation(
        tender_id=tender.id,
        company_id=company.id,
        is_winner=True,
    )
    db.add(participation)

    candidate = TenderCandidate(
        tender_id=tender.id,
        company_id=company.id,
        score=0.85,
        reason="Высокая активность в регионе",
    )
    db.add(candidate)
    db.commit()

    return {"db": db, "tender": tender, "company": company}


# ---------------------------------------------------------------------------
# /status
# ---------------------------------------------------------------------------

class TestCmdStatus:
    async def test_status_shows_counts(self, seeded):
        from app.bot.handlers import cmd_status

        msg = _make_message("/status")
        with patch("app.bot.handlers.get_session", _session_ctx(seeded["db"])):
            await cmd_status(msg)

        msg.answer.assert_called_once()
        text = msg.answer.call_args[0][0]
        assert "Тендеры" in text
        assert "Компании" in text
        assert "Контакты" in text

    async def test_status_shows_source(self, seeded):
        from app.bot.handlers import cmd_status

        msg = _make_message("/status")
        with patch("app.bot.handlers.get_session", _session_ctx(seeded["db"])):
            await cmd_status(msg)

        text = msg.answer.call_args[0][0]
        # settings.source должен присутствовать (по умолчанию "fixture")
        assert "source" in text

    async def test_status_last_run_dash_when_never(self, seeded):
        from app.bot.handlers import cmd_status
        import app.runtime_state as rs

        # Сбрасываем timestamps
        rs._last_monitor_run = None
        rs._last_history_run = None

        msg = _make_message("/status")
        with patch("app.bot.handlers.get_session", _session_ctx(seeded["db"])):
            await cmd_status(msg)

        text = msg.answer.call_args[0][0]
        # "—" должен появиться дважды — для монитора и истории
        assert text.count("—") >= 2


# ---------------------------------------------------------------------------
# /backfill
# ---------------------------------------------------------------------------

class TestCmdBackfill:
    async def test_non_admin_refused(self, seeded):
        from app.bot.handlers import cmd_backfill

        msg = _make_message("/backfill поставка", user_id=9999)
        with patch("app.bot.roles.settings") as mock_settings:
            mock_settings.admin_ids = [1]  # 9999 не admin
            await cmd_backfill(msg)

        text = msg.answer.call_args[0][0]
        assert "администратор" in text.lower() or "⛔" in text

    async def test_admin_no_args_shows_usage(self, seeded):
        from app.bot.handlers import cmd_backfill

        msg = _make_message("/backfill", user_id=1)
        with patch("app.bot.roles.settings") as mock_settings:
            mock_settings.admin_ids = [1]
            await cmd_backfill(msg)

        text = msg.answer.call_args[0][0]
        assert "Использование" in text or "backfill" in text.lower()

    async def test_admin_runs_backfill(self, seeded):
        from app.bot.handlers import cmd_backfill
        from app.pipeline import HistoryIngestSummary

        fake_summary = HistoryIngestSummary(new=3, duplicates=1, filtered=0, errors=0)

        msg = _make_message("/backfill поставка оборудования", user_id=1)
        with (
            patch("app.bot.roles.settings") as mock_settings,
            patch("app.bot.handlers.run_backfill_sync", return_value=fake_summary) as mock_rbf,
        ):
            mock_settings.admin_ids = [1]
            # asyncio.to_thread вызовет run_backfill_sync в потоке;
            # наш mock — обычная функция, to_thread её запустит нормально
            await cmd_backfill(msg)

        calls = [c[0][0] for c in msg.answer.call_args_list]
        # Первый ответ — "⏳ Запускаю…"
        assert any("⏳" in t for t in calls)
        # Второй — итог
        summary_text = calls[-1]
        assert "3" in summary_text   # new=3
        assert "1" in summary_text   # duplicates=1

    async def test_backfill_exception_replies_error(self, seeded):
        from app.bot.handlers import cmd_backfill

        msg = _make_message("/backfill что-то", user_id=1)
        with (
            patch("app.bot.roles.settings") as mock_settings,
            patch("app.bot.handlers.run_backfill_sync", side_effect=RuntimeError("сеть недоступна")),
        ):
            mock_settings.admin_ids = [1]
            await cmd_backfill(msg)

        calls = [c[0][0] for c in msg.answer.call_args_list]
        assert any("❌" in t or "Ошибка" in t for t in calls)


# ---------------------------------------------------------------------------
# /candidates
# ---------------------------------------------------------------------------

class TestCmdCandidates:
    async def test_no_args_shows_usage(self, seeded):
        from app.bot.handlers import cmd_candidates

        msg = _make_message("/candidates")
        with patch("app.bot.handlers.get_session", _session_ctx(seeded["db"])):
            await cmd_candidates(msg)

        text = msg.answer.call_args[0][0]
        assert "Использование" in text

    async def test_not_found(self, seeded):
        from app.bot.handlers import cmd_candidates

        msg = _make_message("/candidates 999999")
        with patch("app.bot.handlers.get_session", _session_ctx(seeded["db"])):
            await cmd_candidates(msg)

        text = msg.answer.call_args[0][0]
        assert "не найден" in text

    async def test_shows_candidate_by_id(self, seeded):
        from app.bot.handlers import cmd_candidates

        tender = seeded["tender"]
        msg = _make_message(f"/candidates {tender.id}")
        with patch("app.bot.handlers.get_session", _session_ctx(seeded["db"])):
            await cmd_candidates(msg)

        text = msg.answer.call_args[0][0]
        assert "ООО Тест-Кандидат" in text
        assert "7700000001" in text
        assert "score" in text.lower() or "0.85" in text

    async def test_shows_candidate_by_number(self, seeded):
        from app.bot.handlers import cmd_candidates

        msg = _make_message("/candidates T-STATUS-001")
        with patch("app.bot.handlers.get_session", _session_ctx(seeded["db"])):
            await cmd_candidates(msg)

        text = msg.answer.call_args[0][0]
        assert "ООО Тест-Кандидат" in text

    async def test_shows_contacts_in_candidates(self, seeded):
        from app.bot.handlers import cmd_candidates

        msg = _make_message("/candidates T-STATUS-001")
        with patch("app.bot.handlers.get_session", _session_ctx(seeded["db"])):
            await cmd_candidates(msg)

        text = msg.answer.call_args[0][0]
        assert "test@example.com" in text or "+79001234567" in text


# ---------------------------------------------------------------------------
# /contacts
# ---------------------------------------------------------------------------

class TestCmdContacts:
    async def test_no_args_shows_usage(self, seeded):
        from app.bot.handlers import cmd_contacts

        msg = _make_message("/contacts")
        with patch("app.bot.handlers.get_session", _session_ctx(seeded["db"])):
            await cmd_contacts(msg)

        text = msg.answer.call_args[0][0]
        assert "Использование" in text

    async def test_not_found(self, seeded):
        from app.bot.handlers import cmd_contacts

        msg = _make_message("/contacts 0000000000")
        with patch("app.bot.handlers.get_session", _session_ctx(seeded["db"])):
            await cmd_contacts(msg)

        text = msg.answer.call_args[0][0]
        assert "не найдена" in text

    async def test_shows_company_and_contacts(self, seeded):
        from app.bot.handlers import cmd_contacts

        msg = _make_message("/contacts 7700000001")
        with patch("app.bot.handlers.get_session", _session_ctx(seeded["db"])):
            await cmd_contacts(msg)

        text = msg.answer.call_args[0][0]
        assert "ООО Тест-Кандидат" in text
        assert "7700000001" in text
        # render_company_card включает контакты
        assert "test@example.com" in text or "+79001234567" in text
