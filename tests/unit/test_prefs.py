"""Unit tests for app/prefs.py — use a tmp path to avoid clobbering real data."""
import json
import pytest
import pathlib
import app.prefs as prefs_module


@pytest.fixture(autouse=True)
def isolated_prefs(tmp_path, monkeypatch):
    """Redirect prefs to a temporary directory so real data/ is untouched."""
    fake_data = tmp_path / "data"
    fake_prefs = fake_data / "runtime_filters.json"
    monkeypatch.setattr(prefs_module, "_DATA_DIR", fake_data)
    monkeypatch.setattr(prefs_module, "_PREFS_FILE", fake_prefs)
    yield fake_prefs


class TestPrefs:
    def test_get_regions_default_empty(self):
        assert prefs_module.get_regions() == []

    def test_set_get_regions(self):
        prefs_module.set_regions(["Москва", "Казань"])
        assert prefs_module.get_regions() == ["Москва", "Казань"]

    def test_set_get_keywords(self):
        prefs_module.set_keywords(["ремонт", "клининг"])
        assert prefs_module.get_keywords() == ["ремонт", "клининг"]

    def test_round_trip_preserves_both(self):
        prefs_module.set_regions(["СПб"])
        prefs_module.set_keywords(["ИТ"])
        assert prefs_module.get_regions() == ["СПб"]
        assert prefs_module.get_keywords() == ["ИТ"]

    def test_malformed_file_fallback(self, isolated_prefs):
        # Write bad JSON — should fall back to empty list
        isolated_prefs.parent.mkdir(parents=True, exist_ok=True)
        isolated_prefs.write_text("{not valid json}", encoding="utf-8")
        assert prefs_module.get_regions() == []
        assert prefs_module.get_keywords() == []

    def test_empty_file_fallback(self, isolated_prefs):
        isolated_prefs.parent.mkdir(parents=True, exist_ok=True)
        isolated_prefs.write_text("", encoding="utf-8")
        assert prefs_module.get_regions() == []

    def test_overwrite_regions(self):
        prefs_module.set_regions(["Москва"])
        prefs_module.set_regions(["Казань"])
        assert prefs_module.get_regions() == ["Казань"]
