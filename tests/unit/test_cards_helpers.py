"""Unit tests for helper functions in app/bot/cards.py"""
import pytest
from app.bot.cards import _esc, _fmt_money


class TestEsc:
    def test_escapes_lt(self):
        assert "&lt;" in _esc("<")

    def test_escapes_gt(self):
        assert "&gt;" in _esc(">")

    def test_escapes_amp(self):
        assert "&amp;" in _esc("&")

    def test_does_not_escape_quotes(self):
        # quote=False means " and ' are left as-is
        assert _esc('"') == '"'
        assert _esc("'") == "'"

    def test_none_becomes_empty(self):
        assert _esc(None) == ""

    def test_plain_text_unchanged(self):
        assert _esc("Hello World") == "Hello World"

    def test_combined(self):
        assert _esc("<b>AT&T</b>") == "&lt;b&gt;AT&amp;T&lt;/b&gt;"


class TestFmtMoney:
    def test_none_returns_label(self):
        assert _fmt_money(None) == "не указана"

    def test_thousands(self):
        assert _fmt_money(1250000) == "1 250 000 ₽"

    def test_small(self):
        assert _fmt_money(500) == "500 ₽"

    def test_zero(self):
        assert _fmt_money(0) == "0 ₽"

    def test_float_input(self):
        # Should cast to int
        assert _fmt_money(4850000.99) == "4 850 000 ₽"

    def test_string_number(self):
        assert _fmt_money("9720000") == "9 720 000 ₽"

    def test_millions(self):
        result = _fmt_money(12400000)
        assert result == "12 400 000 ₽"
