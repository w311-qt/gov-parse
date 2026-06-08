"""Unit tests for the pure helper _normalize in app/services/intelligence.py"""
import pytest
from app.services.intelligence import _normalize


class TestNormalize:
    def test_zero_value(self):
        assert _normalize(0, 10) == pytest.approx(0.0)

    def test_max_equals_zero_returns_zero(self):
        assert _normalize(5, 0) == pytest.approx(0.0)

    def test_value_equals_max(self):
        assert _normalize(10, 10) == pytest.approx(1.0)

    def test_mid_value(self):
        assert _normalize(5, 10) == pytest.approx(0.5)

    def test_float_inputs(self):
        assert _normalize(2.5, 5.0) == pytest.approx(0.5)

    def test_both_zero(self):
        assert _normalize(0, 0) == pytest.approx(0.0)
