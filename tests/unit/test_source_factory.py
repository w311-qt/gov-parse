"""Unit tests for app/sources/factory.py — build_source()."""
import pytest

import app.config as config_module
import app.prefs as prefs_module
from app.sources.factory import build_source, build_history_source
from app.sources.fixture import FixtureSource
from app.sources.eis.portal import (
    EisNoticesSource, EisPortalSource, MultiSearchNoticesSource,
    EisContractsSearchSource, MultiSearchContractsSource,
)


@pytest.fixture
def isolated_prefs(tmp_path, monkeypatch):
    """Свежий per-test файл фильтров, чтобы наборы не текли между тестами."""
    monkeypatch.setattr(prefs_module, "_DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(prefs_module, "_PREFS_FILE", tmp_path / "data" / "runtime_filters.json")
    yield


class TestMultiSearchNoticesSource:
    def test_dedup_across_searches(self, monkeypatch):
        from app.sources.eis import portal
        from app.sources.base import RawTender

        calls = []

        class FakeSub:
            def __init__(self, search_string=None, **kw):
                self.s = search_string
                calls.append(search_string)

            def fetch(self):
                if self.s == "кровля":
                    yield RawTender(tender_number="1", title="t1")
                    yield RawTender(tender_number="2", title="t2")
                else:
                    yield RawTender(tender_number="2", title="dup")  # дубль
                    yield RawTender(tender_number="3", title="t3")

        monkeypatch.setattr(portal, "EisNoticesSource", FakeSub)
        src = portal.MultiSearchNoticesSource(["кровля", "мебель"], client=object())
        nums = [r.tender_number for r in src.fetch()]
        assert nums == ["1", "2", "3"]      # дубль "2" не повторился
        assert calls == ["кровля", "мебель"]  # по поиску на слово


class TestBuildSourceUserKeywords:
    def test_user_keywords_drive_multi_search(self, monkeypatch, isolated_prefs):
        monkeypatch.setattr(config_module.settings, "source", "eis_notices")
        monkeypatch.setattr(config_module.settings, "eis_search_string", "из_env")
        prefs_module.add_profile(111, "A", keywords=["кровля"])
        prefs_module.add_profile(222, "B", keywords=["мебель", "кровля"])
        src = build_source()
        assert isinstance(src, MultiSearchNoticesSource)
        # объединение слов всех пользователей, .env игнорируется
        assert src._search_strings == ["кровля", "мебель"]

    def test_single_user_keyword_uses_plain_source(self, monkeypatch, isolated_prefs):
        monkeypatch.setattr(config_module.settings, "source", "eis_notices")
        prefs_module.add_profile(111, "A", keywords=["кровля"])
        src = build_source()
        assert isinstance(src, EisNoticesSource)
        assert src._search_string == "кровля"

    def test_no_users_falls_back_to_env(self, monkeypatch, isolated_prefs):
        monkeypatch.setattr(config_module.settings, "source", "eis_notices")
        monkeypatch.setattr(config_module.settings, "eis_search_string", "из_env")
        src = build_source()
        assert isinstance(src, EisNoticesSource)
        assert src._search_string == "из_env"


class TestBuildHistorySourceUserKeywords:
    def test_user_keywords_drive_multi_search(self, monkeypatch, isolated_prefs):
        monkeypatch.setattr(config_module.settings, "history_search_string", "из_env")
        prefs_module.add_profile(111, "A", keywords=["кровля"])
        prefs_module.add_profile(222, "B", keywords=["мебель", "кровля"])
        src = build_history_source()
        assert isinstance(src, MultiSearchContractsSource)
        assert src._search_strings == ["кровля", "мебель"]

    def test_no_users_falls_back_to_env(self, monkeypatch, isolated_prefs):
        monkeypatch.setattr(config_module.settings, "history_search_string", "из_env")
        src = build_history_source()
        assert isinstance(src, EisContractsSearchSource)
        assert src._search_string == "из_env"


class TestBuildSourceDefault:
    def test_default_returns_fixture(self, monkeypatch):
        """При source='fixture' (умолчание) возвращается FixtureSource."""
        monkeypatch.setattr(config_module.settings, "source", "fixture")
        src = build_source()
        assert isinstance(src, FixtureSource)

    def test_unknown_value_falls_back_to_fixture(self, monkeypatch):
        """Неизвестное значение source тоже даёт FixtureSource."""
        monkeypatch.setattr(config_module.settings, "source", "unknown_value")
        src = build_source()
        assert isinstance(src, FixtureSource)

    def test_empty_source_falls_back_to_fixture(self, monkeypatch):
        """Пустая строка source тоже даёт FixtureSource."""
        monkeypatch.setattr(config_module.settings, "source", "")
        src = build_source()
        assert isinstance(src, FixtureSource)


class TestBuildSourceEisNotices:
    def test_returns_eis_notices_source(self, monkeypatch):
        """source='eis_notices' возвращает EisNoticesSource."""
        monkeypatch.setattr(config_module.settings, "source", "eis_notices")
        monkeypatch.setattr(config_module.settings, "eis_search_string", "ремонт кровли")
        monkeypatch.setattr(config_module.settings, "eis_fz44", True)
        monkeypatch.setattr(config_module.settings, "eis_fz223", False)
        monkeypatch.setattr(config_module.settings, "eis_max_results", 5)
        src = build_source()
        assert isinstance(src, EisNoticesSource)

    def test_search_string_passed_directly(self, monkeypatch):
        """Явно заданный eis_search_string передаётся как есть."""
        monkeypatch.setattr(config_module.settings, "source", "eis_notices")
        monkeypatch.setattr(config_module.settings, "eis_search_string", "  поставка  ")
        monkeypatch.setattr(config_module.settings, "eis_fz44", True)
        monkeypatch.setattr(config_module.settings, "eis_fz223", False)
        monkeypatch.setattr(config_module.settings, "eis_max_results", 10)
        src = build_source()
        assert isinstance(src, EisNoticesSource)
        assert src._search_string == "поставка"

    def test_search_string_falls_back_to_keywords(self, monkeypatch):
        """Пустой eis_search_string → строится из keyword_list."""
        monkeypatch.setattr(config_module.settings, "source", "eis_notices")
        monkeypatch.setattr(config_module.settings, "eis_search_string", "")
        monkeypatch.setattr(config_module.settings, "keywords", "ремонт,кровля")
        monkeypatch.setattr(config_module.settings, "eis_fz44", True)
        monkeypatch.setattr(config_module.settings, "eis_fz223", False)
        monkeypatch.setattr(config_module.settings, "eis_max_results", 10)
        src = build_source()
        assert isinstance(src, EisNoticesSource)
        assert src._search_string == "ремонт кровля"

    def test_search_string_none_when_both_empty(self, monkeypatch):
        """Пустые eis_search_string и keywords → search_string=None."""
        monkeypatch.setattr(config_module.settings, "source", "eis_notices")
        monkeypatch.setattr(config_module.settings, "eis_search_string", "")
        monkeypatch.setattr(config_module.settings, "keywords", "")
        monkeypatch.setattr(config_module.settings, "eis_fz44", True)
        monkeypatch.setattr(config_module.settings, "eis_fz223", False)
        monkeypatch.setattr(config_module.settings, "eis_max_results", 10)
        src = build_source()
        assert isinstance(src, EisNoticesSource)
        assert src._search_string is None

    def test_fz_flags_propagated(self, monkeypatch):
        """Флаги fz44/fz223 передаются в EisNoticesSource."""
        monkeypatch.setattr(config_module.settings, "source", "eis_notices")
        monkeypatch.setattr(config_module.settings, "eis_search_string", "")
        monkeypatch.setattr(config_module.settings, "keywords", "")
        monkeypatch.setattr(config_module.settings, "eis_fz44", False)
        monkeypatch.setattr(config_module.settings, "eis_fz223", True)
        monkeypatch.setattr(config_module.settings, "eis_max_results", 20)
        src = build_source()
        assert isinstance(src, EisNoticesSource)
        assert src._fz44 is False
        assert src._fz223 is True
        assert src._max_results == 20


class TestBuildSourceEisContracts:
    def test_returns_eis_portal_source(self, monkeypatch):
        """source='eis_contracts' возвращает EisPortalSource."""
        monkeypatch.setattr(config_module.settings, "source", "eis_contracts")
        monkeypatch.setattr(
            config_module.settings,
            "eis_reestr_numbers",
            "2230140266324000009,2230140266324000010",
        )
        src = build_source()
        assert isinstance(src, EisPortalSource)

    def test_reestr_numbers_parsed(self, monkeypatch):
        """Реестровые номера корректно распарсиваются и передаются."""
        monkeypatch.setattr(config_module.settings, "source", "eis_contracts")
        monkeypatch.setattr(
            config_module.settings,
            "eis_reestr_numbers",
            " 111 , 222 , 333 ",
        )
        src = build_source()
        assert isinstance(src, EisPortalSource)
        assert src._reestr_numbers == ["111", "222", "333"]

    def test_empty_reestr_numbers(self, monkeypatch):
        """Пустые eis_reestr_numbers → пустой список номеров."""
        monkeypatch.setattr(config_module.settings, "source", "eis_contracts")
        monkeypatch.setattr(config_module.settings, "eis_reestr_numbers", "")
        src = build_source()
        assert isinstance(src, EisPortalSource)
        assert src._reestr_numbers == []
