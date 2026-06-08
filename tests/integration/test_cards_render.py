"""Integration tests for bot/cards.py render functions."""
import pytest
from app.db.models import Tender, Company, Contact, TenderCandidate


class TestRenderTenderCard:
    def test_renders_basic_tender(self, db):
        """Minimal tender renders without crash."""
        from app.bot.cards import render_tender_card
        tender = Tender(
            tender_number="TEST-001",
            title="Тестовый тендер",
            region="Москва",
            budget=1000000,
            status="active",
        )
        db.add(tender)
        db.flush()
        card = render_tender_card(db, tender)
        assert "TEST-001" in card
        assert "Тестовый тендер" in card

    def test_renders_region_and_budget(self, db):
        from app.bot.cards import render_tender_card
        tender = Tender(
            tender_number="T-002",
            title="Тендер с регионом",
            region="Санкт-Петербург",
            budget=5000000,
            law="44",
            status="active",
        )
        db.add(tender)
        db.flush()
        card = render_tender_card(db, tender)
        assert "Санкт-Петербург" in card
        assert "5 000 000" in card
        assert "44-ФЗ" in card

    def test_renders_candidate_section(self, db):
        """Tender with a candidate renders the candidates section."""
        from app.bot.cards import render_tender_card
        company = Company(name="ООО Тест")
        db.add(company)
        db.flush()

        tender = Tender(
            tender_number="T-003",
            title="Тендер с кандидатами",
            status="active",
        )
        db.add(tender)
        db.flush()

        candidate = TenderCandidate(
            tender_id=tender.id,
            company_id=company.id,
            score=0.75,
            reason="Тест",
        )
        db.add(candidate)
        db.flush()

        card = render_tender_card(db, tender)
        assert "Вероятные исполнители" in card
        assert "ООО Тест" in card

    def test_renders_no_budget(self, db):
        from app.bot.cards import render_tender_card
        tender = Tender(
            tender_number="T-004",
            title="Без бюджета",
            budget=None,
            status="active",
        )
        db.add(tender)
        db.flush()
        card = render_tender_card(db, tender)
        assert "не указана" in card

    def test_renders_source_url(self, db):
        from app.bot.cards import render_tender_card
        tender = Tender(
            tender_number="T-005",
            title="Со ссылкой",
            source_url="https://zakupki.gov.ru/test",
            status="active",
        )
        db.add(tender)
        db.flush()
        card = render_tender_card(db, tender)
        assert "zakupki.gov.ru" in card

    def test_renders_contacts_for_candidate(self, db):
        """Candidate with email contact renders email in card."""
        from app.bot.cards import render_tender_card
        company = Company(name="КонтактКомпания")
        db.add(company)
        db.flush()

        contact = Contact(
            company_id=company.id,
            type="email",
            value="info@contact.ru",
            source="site",
            confidence_score=0.8,
        )
        db.add(contact)

        tender = Tender(
            tender_number="T-006",
            title="Тендер с контактами кандидата",
            status="active",
        )
        db.add(tender)
        db.flush()

        candidate = TenderCandidate(
            tender_id=tender.id,
            company_id=company.id,
            score=0.9,
            reason="Контакты",
        )
        db.add(candidate)
        db.flush()

        card = render_tender_card(db, tender)
        assert "info@contact.ru" in card


class TestRenderCompanyCard:
    def test_renders_basic_company(self, db):
        from app.bot.cards import render_company_card
        company = Company(
            name="ООО «Пример»",
            inn="7701234567",
            ogrn="1177746123456",
            website="https://example.ru",
            address="г. Москва, ул. Примерная, д. 1",
        )
        db.add(company)
        db.flush()

        card = render_company_card(db, company)
        assert "ООО «Пример»" in card
        assert "7701234567" in card
        assert "example.ru" in card

    def test_renders_company_contacts(self, db):
        from app.bot.cards import render_company_card
        company = Company(name="КонтактоКомпания")
        db.add(company)
        db.flush()

        contacts = [
            Contact(company_id=company.id, type="email",
                    value="ceo@test.ru", source="site", confidence_score=0.9),
            Contact(company_id=company.id, type="phone",
                    value="+79161234567", source="site", confidence_score=0.7),
            Contact(company_id=company.id, type="person",
                    value="Петров Пётр Петрович", source="dadata",
                    confidence_score=0.9, role="Директор"),
        ]
        for c in contacts:
            db.add(c)
        db.flush()

        card = render_company_card(db, company)
        assert "ceo@test.ru" in card
        assert "+79161234567" in card
        assert "Петров Пётр Петрович" in card
        assert "Директор" in card

    def test_renders_empty_company(self, db):
        from app.bot.cards import render_company_card
        company = Company(name="Минималист")
        db.add(company)
        db.flush()
        card = render_company_card(db, company)
        assert "Минималист" in card
