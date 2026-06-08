"""Integration tests for FastAPI endpoints."""
import pytest
from fastapi.testclient import TestClient

from app.api.main import app

client = TestClient(app)


class TestHealthEndpoint:
    def test_health_200(self):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json() == {"status": "ok"}


class TestTendersEndpoints:
    def test_list_tenders_empty(self, db):
        resp = client.get("/tenders")
        assert resp.status_code == 200
        data = resp.json()
        assert isinstance(data, list)

    def test_list_tenders_seeded(self, seeded_db):
        resp = client.get("/tenders")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) >= 6

    def test_list_tenders_limit(self, seeded_db):
        resp = client.get("/tenders?limit=2")
        assert resp.status_code == 200
        assert len(resp.json()) <= 2

    def test_get_tender_200(self, seeded_db):
        # Get ID of first tender
        from app.db.models import Tender
        tender = seeded_db.query(Tender).first()
        resp = client.get(f"/tenders/{tender.id}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == tender.id
        assert "candidates" in data

    def test_get_tender_404(self, seeded_db):
        resp = client.get("/tenders/999999")
        assert resp.status_code == 404

    def test_tender_response_fields(self, seeded_db):
        from app.db.models import Tender
        tender = seeded_db.query(Tender).first()
        resp = client.get(f"/tenders/{tender.id}")
        data = resp.json()
        for field in ("id", "number", "title", "region", "candidates"):
            assert field in data


class TestCompaniesEndpoints:
    def test_get_company_200(self, seeded_db):
        from app.db.models import Company
        company = seeded_db.query(Company).filter(
            Company.inn.isnot(None)
        ).first()
        assert company is not None
        resp = client.get(f"/companies/{company.inn}")
        assert resp.status_code == 200
        data = resp.json()
        assert data["inn"] == company.inn

    def test_get_company_404(self, seeded_db):
        resp = client.get("/companies/0000000000")
        assert resp.status_code == 404

    def test_company_response_has_contacts(self, seeded_db):
        from app.db.models import Company
        company = seeded_db.query(Company).filter(
            Company.inn.isnot(None)
        ).first()
        resp = client.get(f"/companies/{company.inn}")
        data = resp.json()
        assert "contacts" in data
        assert isinstance(data["contacts"], list)


class TestIngestEndpoint:
    def test_post_ingest_200(self, db):
        resp = client.post("/ingest")
        assert resp.status_code == 200
        data = resp.json()
        assert "tenders_processed" in data
        assert "total_candidates" in data
        assert "total_contacts" in data

    def test_post_ingest_returns_count(self, db):
        resp = client.post("/ingest")
        data = resp.json()
        assert data["tenders_processed"] == 6
