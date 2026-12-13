"""Unit tests for app/presets.py — применение готовых наборов."""
import pytest
import app.prefs as prefs_module
from app import presets


@pytest.fixture(autouse=True)
def isolated_prefs(tmp_path, monkeypatch):
    fake_data = tmp_path / "data"
    monkeypatch.setattr(prefs_module, "_DATA_DIR", fake_data)
    monkeypatch.setattr(prefs_module, "_PREFS_FILE", fake_data / "runtime_filters.json")
    yield


U = 555


def test_apply_known_preset_adds_profile():
    preset = presets.apply_preset(U, "blago2026")
    assert preset is not None
    p = prefs_module.get_user_profiles(U)[0]
    # материалы — в keywords (обязательное условие), виды работ — в search_terms
    assert "брусчатка" in p["keywords"]
    assert "благоустройство" in p["search_terms"]
    assert p["days"] == 10
    assert p["year"] == 2026


def test_apply_unknown_preset_noop():
    assert presets.apply_preset(U, "nope") is None
    assert prefs_module.get_user_profiles(U) == []


def test_materials_drive_search_and_filter():
    """Виды работ расширяют поисковые запросы, но не ослабляют фильтр."""
    presets.apply_preset(U, "blago2026")
    queries = prefs_module.get_search_queries()
    assert "брусчатка" in queries          # материал-запрос
    assert "ремонт дороги" in queries      # вид работ как доп. запрос
