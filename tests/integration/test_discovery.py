"""Integration tests for ContactDiscoveryService."""
import pathlib
import pytest
import respx
import httpx

from app.db.models import Company, Contact

BASE_DIR = pathlib.Path(__file__).parent.parent.parent
HOME_HTML = (BASE_DIR / "fixtures" / "sites" / "stroy_home.html").read_text(encoding="utf-8")
CONTACTS_HTML = (BASE_DIR / "fixtures" / "sites" / "stroy_contacts.html").read_text(encoding="utf-8")

DADATA_URL = "https://suggestions.dadata.ru/suggestions/api/4_1/rs/findById/party"

SAMPLE_SUGGESTION = {
    "value": "ООО «СтройМастер»",
    "data": {
        "inn": "7701234567",
        "ogrn": "1177746123456",
        "name": {"short_with_opf": "ООО «СтройМастер»"},
        "address": {"value": "г. Москва, ул. Строителей, д. 12"},
        "management": {
            "name": "Иванов Иван Иванович",
            "post": "Генеральный директор",
        },
    },
}


@pytest.fixture()
def company_with_site(db):
    """Create a Company with website + inn in the test DB."""
    company = Company(
        name="ООО «СтройМастер»",
        inn="7701234567",
        website="https://stroydome-test.ru",
    )
    db.add(company)
    db.flush()
    db.commit()
    return company


@pytest.fixture()
def mock_network():
    """respx mock for site and dadata."""
    with respx.mock(assert_all_called=False) as mock:
        # Home page
        mock.get("https://stroydome-test.ru").mock(
            return_value=httpx.Response(
                200, text=HOME_HTML,
                headers={"content-type": "text/html; charset=utf-8"},
            )
        )
        # Contacts page — URL varies; use pattern
        mock.get(url__regex=r"https://stroydome-test\.ru/.*").mock(
            return_value=httpx.Response(
                200, text=CONTACTS_HTML,
                headers={"content-type": "text/html; charset=utf-8"},
            )
        )
        # DaData
        mock.post(DADATA_URL).mock(
            return_value=httpx.Response(
                200, json={"suggestions": [SAMPLE_SUGGESTION]},
            )
        )
        yield mock


class TestContactDiscovery:
    def test_discover_finds_contacts(self, db, company_with_site, mock_network):
        from app.contacts.dadata import DaData
        from app.contacts.discovery import ContactDiscoveryService

        svc = ContactDiscoveryService(DaData("fake_token"))
        result = svc.discover(db, company_with_site)
        db.commit()

        assert result.found > 0

    def test_discover_persists_emails(self, db, company_with_site, mock_network):
        from app.contacts.dadata import DaData
        from app.contacts.discovery import ContactDiscoveryService

        svc = ContactDiscoveryService(DaData("fake_token"))
        svc.discover(db, company_with_site)
        db.commit()

        emails = (
            db.query(Contact)
            .filter_by(company_id=company_with_site.id, type="email")
            .all()
        )
        assert len(emails) >= 1

    def test_discover_persists_person_from_dadata(self, db, company_with_site, mock_network):
        from app.contacts.dadata import DaData
        from app.contacts.discovery import ContactDiscoveryService

        svc = ContactDiscoveryService(DaData("fake_token"))
        svc.discover(db, company_with_site)
        db.commit()

        persons = (
            db.query(Contact)
            .filter_by(company_id=company_with_site.id, type="person")
            .all()
        )
        assert len(persons) >= 1
        assert any("Иванов" in p.value for p in persons)

    def test_discover_dedup_second_run(self, db, company_with_site, mock_network):
        from app.contacts.dadata import DaData
        from app.contacts.discovery import ContactDiscoveryService

        svc = ContactDiscoveryService(DaData("fake_token"))
        r1 = svc.discover(db, company_with_site)
        db.commit()
        r2 = svc.discover(db, company_with_site)
        db.commit()

        assert r2.found == 0  # no new contacts on second run

    def test_discover_confidence_set(self, db, company_with_site, mock_network):
        from app.contacts.dadata import DaData
        from app.contacts.discovery import ContactDiscoveryService

        svc = ContactDiscoveryService(DaData("fake_token"))
        svc.discover(db, company_with_site)
        db.commit()

        contacts = (
            db.query(Contact)
            .filter_by(company_id=company_with_site.id)
            .all()
        )
        for c in contacts:
            assert 0.0 < c.confidence_score <= 1.0

    def test_discover_without_dadata_still_finds_site_contacts(self, db, mock_network):
        """No DaData token → site-only discovery."""
        from app.contacts.dadata import DaData
        from app.contacts.discovery import ContactDiscoveryService

        company = Company(
            name="СайтКомпания",
            inn=None,
            website="https://stroydome-test.ru",
        )
        db.add(company)
        db.flush()
        db.commit()

        svc = ContactDiscoveryService(DaData(""))  # empty token → unavailable
        result = svc.discover(db, company)
        db.commit()

        emails = (
            db.query(Contact)
            .filter_by(company_id=company.id, type="email")
            .all()
        )
        assert len(emails) >= 1
