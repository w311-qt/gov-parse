"""Integration tests for app/contacts/dadata.py"""
import pytest
import respx
import httpx

DADATA_URL = "https://suggestions.dadata.ru/suggestions/api/4_1/rs/findById/party"

SAMPLE_SUGGESTION = {
    "value": "ООО «СтройМастер»",
    "data": {
        "inn": "7701234567",
        "ogrn": "1177746123456",
        "name": {
            "short_with_opf": "ООО «СтройМастер»",
            "full_with_opf": "Общество с ограниченной ответственностью «СтройМастер»",
        },
        "address": {
            "value": "г. Москва, ул. Строителей, д. 12"
        },
        "management": {
            "name": "Иванов Иван Иванович",
            "post": "Генеральный директор",
        },
    },
}


class TestDaDataAvailable:
    def test_empty_token_not_available(self):
        from app.contacts.dadata import DaData
        d = DaData("")
        assert d.available() is False

    def test_with_token_available(self):
        from app.contacts.dadata import DaData
        d = DaData("some_token")
        assert d.available() is True

    def test_find_by_inn_no_token_returns_none(self):
        from app.contacts.dadata import DaData
        d = DaData("")
        assert d.find_by_inn("7701234567") is None


class TestDaDataFindByInn:
    def test_find_by_inn_with_mock(self):
        from app.contacts.dadata import DaData
        with respx.mock(assert_all_called=False) as mock:
            mock.post(DADATA_URL).mock(
                return_value=httpx.Response(
                    200,
                    json={"suggestions": [SAMPLE_SUGGESTION]},
                )
            )
            d = DaData("test_token")
            result = d.find_by_inn("7701234567")
        assert result is not None
        assert result["value"] == "ООО «СтройМастер»"

    def test_find_by_inn_empty_suggestions(self):
        from app.contacts.dadata import DaData
        with respx.mock(assert_all_called=False) as mock:
            mock.post(DADATA_URL).mock(
                return_value=httpx.Response(200, json={"suggestions": []})
            )
            d = DaData("test_token")
            result = d.find_by_inn("7701234567")
        assert result is None

    def test_find_by_inn_network_error_returns_none(self):
        from app.contacts.dadata import DaData
        with respx.mock(assert_all_called=False) as mock:
            mock.post(DADATA_URL).mock(side_effect=httpx.ConnectError("failed"))
            d = DaData("test_token")
            result = d.find_by_inn("7701234567")
        assert result is None


class TestDaDataParse:
    def test_parse_name(self):
        from app.contacts.dadata import DaData
        d = DaData("token")
        parsed = d.parse(SAMPLE_SUGGESTION)
        assert parsed["name"] == "ООО «СтройМастер»"

    def test_parse_inn(self):
        from app.contacts.dadata import DaData
        d = DaData("token")
        parsed = d.parse(SAMPLE_SUGGESTION)
        assert parsed["inn"] == "7701234567"

    def test_parse_ogrn(self):
        from app.contacts.dadata import DaData
        d = DaData("token")
        parsed = d.parse(SAMPLE_SUGGESTION)
        assert parsed["ogrn"] == "1177746123456"

    def test_parse_address(self):
        from app.contacts.dadata import DaData
        d = DaData("token")
        parsed = d.parse(SAMPLE_SUGGESTION)
        assert "Москва" in parsed["address"]

    def test_parse_management(self):
        from app.contacts.dadata import DaData
        d = DaData("token")
        parsed = d.parse(SAMPLE_SUGGESTION)
        mgmt = parsed["management"]
        assert len(mgmt) >= 1
        assert mgmt[0]["name"] == "Иванов Иван Иванович"
        assert "директор" in mgmt[0]["role"].lower()

    def test_parse_no_management(self):
        from app.contacts.dadata import DaData
        suggestion = {
            "value": "ООО «Тест»",
            "data": {
                "inn": "1234567890",
                "ogrn": "1111111111111",
                "address": {"value": ""},
                "management": None,
            },
        }
        d = DaData("token")
        parsed = d.parse(suggestion)
        assert parsed["management"] == []
