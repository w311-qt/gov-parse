"""Unit tests for app/prefs.py — персональные фильтры (per-user)."""
import json
import pytest
import app.prefs as prefs_module
import app.config as config_module


@pytest.fixture(autouse=True)
def isolated_prefs(tmp_path, monkeypatch):
    """Redirect prefs to a temporary directory so real data/ is untouched."""
    fake_data = tmp_path / "data"
    fake_prefs = fake_data / "runtime_filters.json"
    monkeypatch.setattr(prefs_module, "_DATA_DIR", fake_data)
    monkeypatch.setattr(prefs_module, "_PREFS_FILE", fake_prefs)
    yield fake_prefs


U1, U2 = 111, 222


class TestUserProfiles:
    def test_new_user_empty(self):
        assert prefs_module.get_user_profiles(U1) == []

    def test_add_and_get(self):
        prefs_module.add_profile(U1, "Москва кровля", regions=["Москва"],
                                 keywords=["кровля"], law="44")
        profiles = prefs_module.get_user_profiles(U1)
        assert profiles == [{
            "name": "Москва кровля", "regions": ["Москва"],
            "keywords": ["кровля"], "law": "44",
        }]

    def test_per_user_isolation(self):
        prefs_module.add_profile(U1, "A", keywords=["кровля"])
        prefs_module.add_profile(U2, "B", keywords=["мебель"])
        assert prefs_module.get_user_profiles(U1)[0]["keywords"] == ["кровля"]
        assert prefs_module.get_user_profiles(U2)[0]["keywords"] == ["мебель"]
        # правка одного не трогает другого
        prefs_module.update_profile(U1, 0, keywords=["ремонт"])
        assert prefs_module.get_user_profiles(U2)[0]["keywords"] == ["мебель"]

    def test_update_and_delete(self):
        prefs_module.add_profile(U1, "A", keywords=["x"])
        prefs_module.update_profile(U1, 0, keywords=["y", "z"])
        assert prefs_module.get_user_profiles(U1)[0]["keywords"] == ["y", "z"]
        prefs_module.delete_profile(U1, 0)
        assert prefs_module.get_user_profiles(U1) == []

    def test_cycle_law(self):
        prefs_module.add_profile(U1, "A")
        assert prefs_module.get_user_profiles(U1)[0]["law"] is None
        prefs_module.cycle_law(U1, 0)
        assert prefs_module.get_user_profiles(U1)[0]["law"] == "44"
        prefs_module.cycle_law(U1, 0)
        assert prefs_module.get_user_profiles(U1)[0]["law"] == "223"
        prefs_module.cycle_law(U1, 0)
        assert prefs_module.get_user_profiles(U1)[0]["law"] is None


class TestGlobalHelpers:
    def test_union_keywords_and_regions(self):
        prefs_module.add_profile(U1, "A", regions=["Москва"], keywords=["кровля"])
        prefs_module.add_profile(U2, "B", regions=["СПб"], keywords=["мебель", "кровля"])
        assert prefs_module.get_all_keywords() == ["кровля", "мебель"]
        assert prefs_module.get_all_regions() == ["Москва", "СПб"]

    def test_empty_when_no_users(self):
        assert prefs_module.get_all_keywords() == []
        assert prefs_module.get_all_regions() == []


class TestSearchQueries:
    def test_keyword_times_region(self):
        # регион разворачивается в каноническое имя и склеивается со словом
        prefs_module.add_profile(U1, "A", regions=["ЯНАО"], keywords=["ремонт дороги"])
        assert prefs_module.get_search_queries() == ["ремонт дороги ямало-ненец"]

    def test_keyword_only(self):
        prefs_module.add_profile(U1, "A", keywords=["кровля", "ремонт"])
        assert prefs_module.get_search_queries() == ["кровля", "ремонт"]

    def test_region_only(self):
        prefs_module.add_profile(U1, "A", regions=["СПб"])
        assert prefs_module.get_search_queries() == ["петербург"]

    def test_empty_profile_skipped(self):
        prefs_module.add_profile(U1, "пусто")  # ни слов, ни региона
        assert prefs_module.get_search_queries() == []

    def test_dedup_preserves_order(self):
        prefs_module.add_profile(U1, "A", keywords=["кровля"])
        prefs_module.add_profile(U2, "B", keywords=["кровля", "мебель"])
        assert prefs_module.get_search_queries() == ["кровля", "мебель"]

    def test_search_terms_extend_queries(self):
        # виды работ (search_terms) добавляются к запросам ЕИС вслед за словами
        prefs_module.add_profile(U1, "A", keywords=["брусчатка"],
                                 search_terms=["благоустройство"])
        assert prefs_module.get_search_queries() == ["брусчатка", "благоустройство"]


class TestOptionalFields:
    def test_days_year_search_terms_persist(self):
        prefs_module.add_profile(U1, "A", keywords=["брусчатка"],
                                 search_terms=["тротуар"], days=10, year=2026)
        p = prefs_module.get_user_profiles(U1)[0]
        assert p["days"] == 10
        assert p["year"] == 2026
        assert p["search_terms"] == ["тротуар"]

    def test_plain_profile_has_no_optional_keys(self):
        # обычный набор не обрастает опциональными ключами (обратная совместимость)
        prefs_module.add_profile(U1, "A", keywords=["кровля"])
        p = prefs_module.get_user_profiles(U1)[0]
        assert set(p) == {"name", "regions", "keywords", "law"}

    def test_zero_or_invalid_days_dropped(self):
        prefs_module.add_profile(U1, "A", keywords=["x"], days=0)
        assert "days" not in prefs_module.get_user_profiles(U1)[0]


class TestSearchDateFrom:
    def test_none_when_no_users(self):
        assert prefs_module.get_search_date_from() is None

    def test_none_when_any_profile_unbounded(self):
        prefs_module.add_profile(U1, "A", keywords=["x"], days=10)
        prefs_module.add_profile(U2, "B", keywords=["y"])  # без days
        assert prefs_module.get_search_date_from() is None

    def test_widest_window_when_all_bounded(self):
        from datetime import datetime, timedelta
        prefs_module.add_profile(U1, "A", keywords=["x"], days=10)
        prefs_module.add_profile(U2, "B", keywords=["y"], days=30)
        expected = (datetime.now() - timedelta(days=30)).strftime("%d.%m.%Y")
        assert prefs_module.get_search_date_from() == expected


class TestMigration:
    def test_legacy_global_profiles_go_to_admins(self, isolated_prefs, monkeypatch):
        monkeypatch.setattr(config_module.settings, "telegram_admin_ids", "111,999")
        isolated_prefs.parent.mkdir(parents=True, exist_ok=True)
        isolated_prefs.write_text(
            json.dumps({"profiles": [
                {"name": "Основной", "regions": ["Москва"], "keywords": ["кровля"]}
            ]}),
            encoding="utf-8",
        )
        # каждый админ получает прежний общий набор
        assert prefs_module.get_user_profiles(111)[0]["keywords"] == ["кровля"]
        assert prefs_module.get_user_profiles(999)[0]["regions"] == ["Москва"]
        # не-админ — пусто
        assert prefs_module.get_user_profiles(555) == []

    def test_legacy_flat_schema_migrates(self, isolated_prefs, monkeypatch):
        monkeypatch.setattr(config_module.settings, "telegram_admin_ids", "111")
        isolated_prefs.parent.mkdir(parents=True, exist_ok=True)
        isolated_prefs.write_text(
            json.dumps({"regions": ["Москва"], "keywords": ["кровля"]}),
            encoding="utf-8",
        )
        p = prefs_module.get_user_profiles(111)
        assert len(p) == 1 and p[0]["name"] == "Основной"
        assert p[0]["keywords"] == ["кровля"]

    def test_malformed_file_fallback(self, isolated_prefs):
        isolated_prefs.parent.mkdir(parents=True, exist_ok=True)
        isolated_prefs.write_text("{not valid json}", encoding="utf-8")
        assert prefs_module.get_user_profiles(111) == []
        assert prefs_module.get_all_keywords() == []
