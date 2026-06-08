"""Unit tests for bot/roles.py and bot/notifier.py."""
import pytest
from unittest.mock import AsyncMock, patch


class TestRoles:
    def test_is_admin_false_no_admins(self):
        from app.bot.roles import is_admin
        with patch("app.bot.roles.settings") as mock_settings:
            mock_settings.admin_ids = []
            assert is_admin(12345) is False

    def test_is_admin_true(self):
        from app.bot.roles import is_admin
        with patch("app.bot.roles.settings") as mock_settings:
            mock_settings.admin_ids = [12345, 67890]
            assert is_admin(12345) is True

    def test_role_of_admin(self):
        from app.bot.roles import role_of
        with patch("app.bot.roles.settings") as mock_settings:
            mock_settings.admin_ids = [42]
            assert role_of(42) == "admin"

    def test_role_of_user(self):
        from app.bot.roles import role_of
        with patch("app.bot.roles.settings") as mock_settings:
            mock_settings.admin_ids = [42]
            assert role_of(999) == "user"


class TestNullNotifier:
    async def test_broadcast_does_not_raise(self):
        from app.bot.notifier import NullNotifier
        notifier = NullNotifier()
        # Should not raise
        await notifier.broadcast("<b>Test message</b>")

    async def test_broadcast_empty_string(self):
        from app.bot.notifier import NullNotifier
        notifier = NullNotifier()
        await notifier.broadcast("")


class TestTelegramNotifier:
    async def test_broadcast_no_recipients(self):
        from app.bot.notifier import TelegramNotifier
        mock_bot = AsyncMock()
        with patch("app.bot.notifier.settings") as mock_settings:
            mock_settings.admin_ids = []
            notifier = TelegramNotifier(mock_bot)
            await notifier.broadcast("test")
            mock_bot.send_message.assert_not_called()

    async def test_broadcast_sends_to_admins(self):
        from app.bot.notifier import TelegramNotifier
        mock_bot = AsyncMock()
        with patch("app.bot.notifier.settings") as mock_settings:
            mock_settings.admin_ids = [111, 222]
            notifier = TelegramNotifier(mock_bot)
            await notifier.broadcast("<b>Hello</b>")
            assert mock_bot.send_message.call_count == 2

    async def test_broadcast_error_does_not_raise(self):
        from app.bot.notifier import TelegramNotifier
        mock_bot = AsyncMock()
        mock_bot.send_message.side_effect = Exception("network error")
        with patch("app.bot.notifier.settings") as mock_settings:
            mock_settings.admin_ids = [111]
            notifier = TelegramNotifier(mock_bot)
            # Should swallow the exception
            await notifier.broadcast("msg")
