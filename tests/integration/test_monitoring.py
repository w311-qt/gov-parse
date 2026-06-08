"""Integration tests for MonitoringService + dedup."""
import pytest
from app.sources.fixture import FixtureSource
from app.services.monitoring import MonitoringService
from app.services.dedup import is_duplicate
from app.db.models import Company, TenderParticipation, Tender


class TestIngestFixtures:
    def test_ingest_new_count(self, db):
        svc = MonitoringService(FixtureSource(), regions=[], keywords=[])
        result = svc.ingest(db)
        db.commit()
        assert result.new == 6

    def test_ingest_creates_companies(self, db):
        svc = MonitoringService(FixtureSource(), regions=[], keywords=[])
        svc.ingest(db)
        db.commit()
        count = db.query(Company).count()
        assert count > 0

    def test_ingest_creates_participations(self, db):
        svc = MonitoringService(FixtureSource(), regions=[], keywords=[])
        svc.ingest(db)
        db.commit()
        count = db.query(TenderParticipation).count()
        assert count > 0

    def test_second_ingest_is_all_duplicates(self, db):
        svc = MonitoringService(FixtureSource(), regions=[], keywords=[])
        svc.ingest(db)
        db.commit()
        result2 = svc.ingest(db)
        db.commit()
        assert result2.new == 0
        assert result2.duplicates == 6

    def test_ingest_result_has_tender_ids(self, db):
        svc = MonitoringService(FixtureSource(), regions=[], keywords=[])
        result = svc.ingest(db)
        db.commit()
        assert len(result.new_tenders) == 6

    def test_all_tenders_in_db(self, db):
        svc = MonitoringService(FixtureSource(), regions=[], keywords=[])
        svc.ingest(db)
        db.commit()
        count = db.query(Tender).count()
        assert count == 6

    def test_region_filter_excludes(self, db):
        # Only Moscow region
        svc = MonitoringService(FixtureSource(), regions=["Москва"], keywords=[])
        result = svc.ingest(db)
        db.commit()
        assert result.new == 2  # 2 moscow tenders
        assert result.filtered > 0

    def test_keyword_filter(self, db):
        svc = MonitoringService(FixtureSource(), regions=[], keywords=["ремонт"])
        result = svc.ingest(db)
        db.commit()
        assert result.new >= 1

    def test_winner_participation(self, db):
        svc = MonitoringService(FixtureSource(), regions=[], keywords=[])
        svc.ingest(db)
        db.commit()
        winner_count = db.query(TenderParticipation).filter(
            TenderParticipation.is_winner == True
        ).count()
        assert winner_count >= 2  # at least first 2 fixtures have winners


class TestDedup:
    def test_is_duplicate_true(self, db):
        svc = MonitoringService(FixtureSource(), regions=[], keywords=[])
        svc.ingest(db)
        db.commit()
        assert is_duplicate(db, "0173200001426000101") is True

    def test_is_duplicate_false(self, db):
        assert is_duplicate(db, "NONEXISTENT-999") is False
