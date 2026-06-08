"""Unit tests для history flow: build_history_source, upsert_company name-match."""
from __future__ import annotations

import pytest

import app.config as config_module


# ---------------------------------------------------------------------------
# build_history_source
# ---------------------------------------------------------------------------

class TestBuildHistorySource:
    def test_returns_eis_contracts_search_source(self, monkeypatch):
        """build_history_source() возвращает EisContractsSearchSource."""
        from app.sources.eis.portal import EisContractsSearchSource
        from app.sources.factory import build_history_source

        monkeypatch.setattr(config_module.settings, "history_search_string", "поставка")
        monkeypatch.setattr(config_module.settings, "history_fz44", True)
        monkeypatch.setattr(config_module.settings, "history_fz223", False)
        monkeypatch.setattr(config_module.settings, "history_max_results", 5)

        src = build_history_source()
        assert isinstance(src, EisContractsSearchSource)
        assert src._search_string == "поставка"
        assert src._fz44 is True
        assert src._fz223 is False
        assert src._max_results == 5

    def test_falls_back_to_keywords(self, monkeypatch):
        """Пустой history_search_string → строится из keywords."""
        from app.sources.eis.portal import EisContractsSearchSource
        from app.sources.factory import build_history_source

        monkeypatch.setattr(config_module.settings, "history_search_string", "")
        monkeypatch.setattr(config_module.settings, "keywords", "ремонт,кровля")
        monkeypatch.setattr(config_module.settings, "history_fz44", True)
        monkeypatch.setattr(config_module.settings, "history_fz223", False)
        monkeypatch.setattr(config_module.settings, "history_max_results", 10)

        src = build_history_source()
        assert isinstance(src, EisContractsSearchSource)
        assert src._search_string == "ремонт кровля"

    def test_none_when_both_empty(self, monkeypatch):
        """Пустые history_search_string и keywords → search_string=None."""
        from app.sources.eis.portal import EisContractsSearchSource
        from app.sources.factory import build_history_source

        monkeypatch.setattr(config_module.settings, "history_search_string", "")
        monkeypatch.setattr(config_module.settings, "keywords", "")
        monkeypatch.setattr(config_module.settings, "history_fz44", True)
        monkeypatch.setattr(config_module.settings, "history_fz223", False)
        monkeypatch.setattr(config_module.settings, "history_max_results", 10)

        src = build_history_source()
        assert isinstance(src, EisContractsSearchSource)
        assert src._search_string is None

    def test_fz_flags_propagated(self, monkeypatch):
        """Флаги fz44/fz223 передаются корректно."""
        from app.sources.eis.portal import EisContractsSearchSource
        from app.sources.factory import build_history_source

        monkeypatch.setattr(config_module.settings, "history_search_string", "")
        monkeypatch.setattr(config_module.settings, "keywords", "")
        monkeypatch.setattr(config_module.settings, "history_fz44", False)
        monkeypatch.setattr(config_module.settings, "history_fz223", True)
        monkeypatch.setattr(config_module.settings, "history_max_results", 20)

        src = build_history_source()
        assert isinstance(src, EisContractsSearchSource)
        assert src._fz44 is False
        assert src._fz223 is True
        assert src._max_results == 20


# ---------------------------------------------------------------------------
# upsert_company — name-match fallback (Task 5)
# ---------------------------------------------------------------------------

class TestUpsertCompanyNameMatch:
    def test_dedup_by_name_when_no_inn(self, db):
        """Компания без ИНН дедуплицируется по точному имени."""
        from app.services.companies import upsert_company
        from app.db.models import Company

        co1 = upsert_company(db, {"name": "ТестБезИНН", "inn": None})
        db.flush()
        assert co1 is not None

        co2 = upsert_company(db, {"name": "ТестБезИНН", "inn": None})
        db.flush()

        count = db.query(Company).filter(Company.name == "ТестБезИНН").count()
        assert count == 1
        assert co1.id == co2.id

    def test_name_match_does_not_affect_inn_match(self, db):
        """Если ИНН есть — матч всё равно по ИНН, а не по имени."""
        from app.services.companies import upsert_company
        from app.db.models import Company

        co1 = upsert_company(db, {"name": "КомпанияА", "inn": "7707083893"})
        db.flush()
        co2 = upsert_company(db, {"name": "КомпанияА изменила название", "inn": "7707083893"})
        db.flush()

        count = db.query(Company).filter(Company.inn == "7707083893").count()
        assert count == 1
        assert co1.id == co2.id

    def test_different_names_no_inn_creates_two_companies(self, db):
        """Разные имена без ИНН создают разные компании."""
        from app.services.companies import upsert_company
        from app.db.models import Company

        co1 = upsert_company(db, {"name": "КомпанияИкс", "inn": None})
        co2 = upsert_company(db, {"name": "КомпанияИгрек", "inn": None})
        db.flush()

        assert co1 is not None
        assert co2 is not None
        assert co1.id != co2.id

    def test_no_name_no_inn_returns_none(self, db):
        """Отсутствие имени и ИНН → None."""
        from app.services.companies import upsert_company

        result = upsert_company(db, {"name": "", "inn": None})
        assert result is None
