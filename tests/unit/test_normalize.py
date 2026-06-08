"""Unit tests for app/services/normalize.py"""
import pytest
from app.services.normalize import (
    clean_text,
    normalize_region,
    normalize_inn,
    normalize_law,
    normalize_budget,
)


class TestCleanText:
    def test_strips_whitespace(self):
        assert clean_text("  hello world  ") == "hello world"

    def test_collapses_internal_spaces(self):
        assert clean_text("foo   bar\t\nbaz") == "foo bar baz"

    def test_none_input(self):
        assert clean_text(None) is None

    def test_empty_string_returns_none(self):
        assert clean_text("   ") is None

    def test_preserves_non_empty(self):
        assert clean_text("a") == "a"


class TestNormalizeRegion:
    def test_trims_spaces(self):
        assert normalize_region("  Москва  ") == "Москва"

    def test_preserves_case(self):
        assert normalize_region("Санкт-Петербург") == "Санкт-Петербург"

    def test_none_input(self):
        assert normalize_region(None) is None

    def test_empty_returns_none(self):
        assert normalize_region("   ") is None

    def test_collapses_internal_spaces(self):
        assert normalize_region("Республика  Татарстан") == "Республика Татарстан"


class TestNormalizeInn:
    def test_valid_10_digits(self):
        assert normalize_inn("7701234567") == "7701234567"

    def test_valid_12_digits(self):
        assert normalize_inn("770123456789") == "770123456789"

    def test_strips_dashes(self):
        assert normalize_inn("77-01234567") == "7701234567"

    def test_strips_spaces(self):
        assert normalize_inn("7701 234567") == "7701234567"

    def test_rejects_11_digits(self):
        assert normalize_inn("12345678901") is None

    def test_rejects_9_digits(self):
        assert normalize_inn("123456789") is None

    def test_none_input(self):
        assert normalize_inn(None) is None

    def test_junk_returns_none(self):
        assert normalize_inn("abc") is None


class TestNormalizeLaw:
    def test_44_fz_full(self):
        assert normalize_law("44-ФЗ") == "44"

    def test_44_plain(self):
        assert normalize_law("44") == "44"

    def test_223(self):
        assert normalize_law("223-ФЗ") == "223"

    def test_223_plain(self):
        assert normalize_law("223") == "223"

    def test_none_input(self):
        assert normalize_law(None) is None

    def test_junk_returns_none(self):
        assert normalize_law("Закон о закупках") is None

    def test_in_sentence(self):
        assert normalize_law("Размещено по Федеральному закону 44-ФЗ") == "44"


class TestNormalizeBudget:
    def test_string_with_spaces_and_comma(self):
        assert normalize_budget("4 850 000,00") == pytest.approx(4850000.0)

    def test_float_passthrough(self):
        assert normalize_budget(1250000.0) == pytest.approx(1250000.0)

    def test_int_passthrough(self):
        assert normalize_budget(500000) == pytest.approx(500000.0)

    def test_none_returns_none(self):
        assert normalize_budget(None) is None

    def test_junk_returns_none(self):
        assert normalize_budget("не указана") is None

    def test_string_with_nbspc(self):
        # non-breaking space
        assert normalize_budget("1 000,00") == pytest.approx(1000.0)

    def test_zero(self):
        assert normalize_budget(0) == pytest.approx(0.0)

    def test_string_float(self):
        assert normalize_budget("3600000.50") == pytest.approx(3600000.5)
