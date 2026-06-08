"""Unit tests for app/contacts/extractors.py"""
import pytest
from app.contacts.extractors import (
    extract_emails,
    extract_phones,
    extract_telegram,
    extract_vk,
    extract_whatsapp,
    extract_max,
    extract_inn,
    extract_ogrn,
)


# ---------------------------------------------------------------------------
# Email
# ---------------------------------------------------------------------------

class TestExtractEmails:
    def test_valid_email(self):
        assert "user@company.ru" in extract_emails("contact: user@company.ru")

    def test_multiple_emails(self):
        result = extract_emails("a@foo.com и b@bar.org")
        assert "a@foo.com" in result
        assert "b@bar.org" in result

    def test_dedup(self):
        result = extract_emails("x@test.ru x@test.ru")
        assert result.count("x@test.ru") == 1

    def test_lowercase(self):
        result = extract_emails("Admin@Company.RU")
        assert "admin@company.ru" in result

    def test_reject_image_local_png(self):
        # local part ends with .png → reject
        result = extract_emails("logo.png@tracker.io is not an email")
        assert not any(".png@" in e for e in result)

    def test_reject_example_com(self):
        assert extract_emails("user@example.com") == []

    def test_reject_at2x(self):
        assert extract_emails("image@2x.png") == []

    def test_reject_at3x(self):
        assert extract_emails("banner@3x.png") == []

    def test_valid_subdomain(self):
        result = extract_emails("dev@mail.company.ru")
        assert "dev@mail.company.ru" in result


# ---------------------------------------------------------------------------
# Phone
# ---------------------------------------------------------------------------

class TestExtractPhones:
    def test_plus7_format(self):
        result = extract_phones("+7 (495) 123-45-67")
        assert "+74951234567" in result

    def test_8_prefix(self):
        result = extract_phones("8 (800) 555-35-35")
        assert "+78005553535" in result

    def test_dash_format(self):
        result = extract_phones("+7-916-987-65-43")
        assert "+79169876543" in result

    def test_multiple_phones(self):
        text = "+7 (495) 123-45-67 и +7 (916) 987-65-43"
        result = extract_phones(text)
        assert len(result) == 2

    def test_reject_tender_number_19digits(self):
        # 19-digit strings are tender numbers, not phones
        result = extract_phones("Тендер 0173200001426000101")
        assert result == []

    def test_reject_all_same_digit(self):
        # body is all zeros
        result = extract_phones("+7 000 000-00-00")
        assert result == []

    def test_dedup(self):
        result = extract_phones("+7 (495) 123-45-67 +7 (495) 123-45-67")
        assert len(result) == 1

    def test_normalize_to_plus7(self):
        result = extract_phones("8-800-100-20-30")
        assert "+78001002030" in result


# ---------------------------------------------------------------------------
# Telegram
# ---------------------------------------------------------------------------

class TestExtractTelegram:
    def test_tme_link(self):
        result = extract_telegram("https://t.me/stroydome_official")
        assert "@stroydome_official" in result

    def test_at_handle(self):
        result = extract_telegram("Наш телеграм: @mycompany_bot")
        assert "@mycompany_bot" in result

    def test_no_extract_from_email(self):
        # email addresses should NOT produce telegram handles
        result = extract_telegram("info@stroydome.ru")
        assert result == []

    def test_no_extract_from_path(self):
        # URLs with @ inside path are not handles
        result = extract_telegram("https://example.com/user@name")
        assert result == []

    def test_excluded_keywords(self):
        # "channel", "username" etc. are blacklisted
        result = extract_telegram("t.me/channel")
        assert result == []

    def test_case_insensitive_link(self):
        result = extract_telegram("T.ME/MyChannel_12")
        assert "@mychannel_12" in result

    def test_dedup(self):
        result = extract_telegram("t.me/handle_one @handle_one")
        assert result.count("@handle_one") == 1


# ---------------------------------------------------------------------------
# VK
# ---------------------------------------------------------------------------

class TestExtractVk:
    def test_vk_link(self):
        result = extract_vk("Мы на VK: vk.com/stroydome")
        assert "https://vk.com/stroydome" in result

    def test_excluded_share(self):
        # "share" prefix is excluded; vk.com/share is filtered but share.php is not
        result = extract_vk("vk.com/share")
        assert result == []

    def test_multiple(self):
        result = extract_vk("vk.com/company1 vk.com/company2")
        assert len(result) == 2


# ---------------------------------------------------------------------------
# WhatsApp
# ---------------------------------------------------------------------------

class TestExtractWhatsapp:
    def test_wa_me(self):
        result = extract_whatsapp("wa.me/79161234567")
        assert "+79161234567" in result

    def test_api_whatsapp(self):
        result = extract_whatsapp("api.whatsapp.com/send?phone=79161234567")
        assert "+79161234567" in result


# ---------------------------------------------------------------------------
# MAX
# ---------------------------------------------------------------------------

class TestExtractMax:
    def test_max_link(self):
        result = extract_max("max.ru/mycompany")
        assert "https://max.ru/mycompany" in result

    def test_empty(self):
        result = extract_max("no max links here")
        assert result == []


# ---------------------------------------------------------------------------
# INN
# ---------------------------------------------------------------------------

class TestExtractInn:
    def test_inn_10_digits(self):
        result = extract_inn("ИНН 7701234567")
        assert "7701234567" in result

    def test_inn_12_digits(self):
        result = extract_inn("ИНН физлица 770123456789")
        assert "770123456789" in result

    def test_reject_19_digits(self):
        # Tender number — 19 digits, should not match
        result = extract_inn("0173200001426000101")
        assert result == []

    def test_reject_all_same(self):
        # all zeros - invalid
        result = extract_inn("0000000000")
        assert result == []

    def test_reject_11_digits(self):
        result = extract_inn("12345678901")  # 11 digits
        assert result == []

    def test_dedup(self):
        result = extract_inn("7701234567 7701234567")
        assert result.count("7701234567") == 1


# ---------------------------------------------------------------------------
# OGRN
# ---------------------------------------------------------------------------

class TestExtractOgrn:
    def test_ogrn_13_digits(self):
        result = extract_ogrn("ОГРН: 1027700123456")
        assert "1027700123456" in result

    def test_ogrn_15_digits(self):
        result = extract_ogrn("ОГРНИП 315774600123456")
        assert "315774600123456" in result

    def test_reject_all_same(self):
        result = extract_ogrn("1111111111111")
        assert result == []
