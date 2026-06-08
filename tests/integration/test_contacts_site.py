"""Integration tests for app/contacts/site.py using respx mocks."""
import pathlib
import pytest
import respx
import httpx

BASE_DIR = pathlib.Path(__file__).parent.parent.parent

HOME_HTML = (BASE_DIR / "fixtures" / "sites" / "stroy_home.html").read_text(encoding="utf-8")
CONTACTS_HTML = (BASE_DIR / "fixtures" / "sites" / "stroy_contacts.html").read_text(encoding="utf-8")

BASE_URL = "https://stroydome.example.ru"
CONTACTS_URL = f"{BASE_URL}/contacts"


@pytest.fixture()
def mock_site():
    """respx mock: home page + contacts subpage."""
    with respx.mock(assert_all_called=False) as mock:
        mock.get(BASE_URL).mock(
            return_value=httpx.Response(
                200,
                text=HOME_HTML,
                headers={"content-type": "text/html; charset=utf-8"},
            )
        )
        mock.get(CONTACTS_URL).mock(
            return_value=httpx.Response(
                200,
                text=CONTACTS_HTML,
                headers={"content-type": "text/html; charset=utf-8"},
            )
        )
        yield mock


class TestScrapesSite:
    def test_emails_found(self, mock_site):
        from app.contacts.site import scrape_site
        result = scrape_site(BASE_URL, timeout=5.0)
        assert len(result["emails"]) >= 1
        assert any("stroydome" in e for e in result["emails"])

    def test_phones_found(self, mock_site):
        from app.contacts.site import scrape_site
        result = scrape_site(BASE_URL, timeout=5.0)
        assert len(result["phones"]) >= 1

    def test_telegram_found(self, mock_site):
        from app.contacts.site import scrape_site
        result = scrape_site(BASE_URL, timeout=5.0)
        assert any("stroydome" in t for t in result["telegram"])

    def test_vk_found(self, mock_site):
        from app.contacts.site import scrape_site
        result = scrape_site(BASE_URL, timeout=5.0)
        assert len(result["vk"]) >= 1

    def test_has_feedback_form(self, mock_site):
        from app.contacts.site import scrape_site
        result = scrape_site(BASE_URL, timeout=5.0)
        assert result["has_feedback_form"] is True

    def test_example_com_filtered(self, mock_site):
        from app.contacts.site import scrape_site
        result = scrape_site(BASE_URL, timeout=5.0)
        # example.com emails must be filtered out
        assert not any("example.com" in e for e in result["emails"])


class TestParseContactsFromHtml:
    def test_emails_from_home_html(self):
        from app.contacts.site import parse_contacts_from_html
        result = parse_contacts_from_html(HOME_HTML)
        assert "info@stroydome.ru" in result["emails"]

    def test_phones_from_home_html(self):
        from app.contacts.site import parse_contacts_from_html
        result = parse_contacts_from_html(HOME_HTML)
        assert "+74951234567" in result["phones"] or "+78005553535" in result["phones"]

    def test_telegram_from_home_html(self):
        from app.contacts.site import parse_contacts_from_html
        result = parse_contacts_from_html(HOME_HTML)
        assert "@stroydome_official" in result["telegram"]

    def test_vk_from_home_html(self):
        from app.contacts.site import parse_contacts_from_html
        result = parse_contacts_from_html(HOME_HTML)
        assert "https://vk.com/stroydome" in result["vk"]

    def test_feedback_form_in_home_html(self):
        from app.contacts.site import parse_contacts_from_html
        result = parse_contacts_from_html(HOME_HTML)
        assert result["has_feedback_form"] is True

    def test_contacts_page_emails(self):
        from app.contacts.site import parse_contacts_from_html
        result = parse_contacts_from_html(CONTACTS_HTML)
        assert "office@stroydome.ru" in result["emails"]
        assert "manager@stroydome.ru" in result["emails"]

    def test_whatsapp_from_contacts_html(self):
        from app.contacts.site import parse_contacts_from_html
        result = parse_contacts_from_html(CONTACTS_HTML)
        assert "+79161234567" in result["whatsapp"]

    def test_vk_contacts_page(self):
        from app.contacts.site import parse_contacts_from_html
        result = parse_contacts_from_html(CONTACTS_HTML)
        assert any("stroydome" in v for v in result["vk"])

    def test_find_contact_pages(self):
        from app.contacts.site import find_contact_pages
        pages = find_contact_pages(BASE_URL, HOME_HTML)
        assert any("contact" in p.lower() for p in pages)
