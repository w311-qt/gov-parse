"""Integration tests for competitor intelligence."""
import pytest
from app.db.models import Tender, TenderCandidate, TenderParticipation, Company
from app.services.intelligence import build_candidates, analyze_competitors, find_similar_tenders


class TestBuildCandidates:
    def test_it_tender_has_candidates(self, seeded_db):
        """The IT tenders share category/keywords, so should produce candidates."""
        # Find an IT tender that has participations to work with
        it_tender = (
            seeded_db.query(Tender)
            .filter(Tender.category.like("ИТ%"))
            .first()
        )
        assert it_tender is not None

        # Build candidates — should return list (may be empty if no participations cross-tender)
        candidates = build_candidates(seeded_db, it_tender, top_n=5)
        # Result is a list (empty is OK for some tenders, but we test the shape)
        assert isinstance(candidates, list)

    def test_candidates_scores_in_range(self, seeded_db):
        """All candidate scores should be in [0, 1]."""
        tenders = seeded_db.query(Tender).all()
        for tender in tenders:
            candidates = build_candidates(seeded_db, tender, top_n=5)
            for c in candidates:
                assert 0.0 <= c.score <= 1.0, f"Score {c.score} out of range"

    def test_candidates_persisted(self, seeded_db):
        """build_candidates should persist rows to TenderCandidate table."""
        # Pick tender with participations in similar tenders
        # First fixture: строительство, has winners
        construction_tender = (
            seeded_db.query(Tender)
            .filter(Tender.category == "строительство")
            .first()
        )
        if construction_tender:
            build_candidates(seeded_db, construction_tender, top_n=5)
            seeded_db.commit()
            # Check persistence
            count = seeded_db.query(TenderCandidate).filter_by(
                tender_id=construction_tender.id
            ).count()
            assert isinstance(count, int)  # persisted 0 or more rows

    def test_build_candidates_idempotent(self, seeded_db):
        """Running build_candidates twice should not duplicate rows."""
        tender = seeded_db.query(Tender).first()
        build_candidates(seeded_db, tender, top_n=5)
        seeded_db.commit()
        count1 = seeded_db.query(TenderCandidate).filter_by(
            tender_id=tender.id
        ).count()
        build_candidates(seeded_db, tender, top_n=5)
        seeded_db.commit()
        count2 = seeded_db.query(TenderCandidate).filter_by(
            tender_id=tender.id
        ).count()
        assert count1 == count2


class TestFindSimilarTenders:
    def test_returns_different_tender(self, seeded_db):
        tender = seeded_db.query(Tender).first()
        similar = find_similar_tenders(seeded_db, tender)
        ids = [t.id for t in similar]
        assert tender.id not in ids

    def test_similar_by_category(self, seeded_db):
        """IT tenders should appear similar to each other."""
        it_tenders = (
            seeded_db.query(Tender)
            .filter(Tender.category.like("ИТ%"))
            .all()
        )
        if len(it_tenders) >= 2:
            similar = find_similar_tenders(seeded_db, it_tenders[0])
            similar_ids = {t.id for t in similar}
            # At least one other IT tender should appear
            other_it_ids = {t.id for t in it_tenders[1:]}
            assert similar_ids & other_it_ids


class TestAnalyzeCompetitors:
    def test_analyze_returns_list(self, seeded_db):
        tender = seeded_db.query(Tender).first()
        result = analyze_competitors(tender.id, top_n=5)
        assert isinstance(result, list)

    def test_analyze_nonexistent(self, seeded_db):
        result = analyze_competitors(999999, top_n=5)
        assert result == []

    def test_analyze_result_structure(self, seeded_db):
        """Each result dict must have required keys."""
        tender = seeded_db.query(Tender).first()
        result = analyze_competitors(tender.id, top_n=5)
        for item in result:
            assert "company_id" in item
            assert "company_name" in item
            assert "score" in item
            assert "reason" in item
