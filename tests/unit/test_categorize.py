"""Unit tests for app/services/categorize.py"""
import pytest
from app.services.categorize import classify


class TestClassify:
    def test_construction(self):
        result = classify("Капитальный ремонт кровли здания школы", "Выполнение работ по ремонту")
        assert result == "строительство"

    def test_it(self):
        result = classify("Поставка компьютерной техники", "Программное обеспечение Astra Linux")
        assert result == "ИТ"

    def test_medicine(self):
        result = classify("Поставка медицинского оборудования ИВЛ", "Аппараты искусственной вентиляции")
        assert result == "медицина"

    def test_cleaning(self):
        result = classify("Услуги клининга и уборки помещений", "Санитарная обработка")
        assert result == "клининг"

    def test_empty_returns_none(self):
        assert classify("", "") is None

    def test_none_args(self):
        assert classify(None, None) is None

    def test_description_only(self):
        result = classify(None, "Ремонт фасада и кровли здания")
        assert result == "строительство"

    def test_title_only(self):
        result = classify("Дезинфекция и уборка", None)
        assert result == "клининг"

    def test_no_match_returns_none(self):
        result = classify("Поздравляем вас с праздником", "Новогоднее поздравление")
        assert result is None

    def test_sed_it(self):
        result = classify("Разработка СЭД для органов власти", "Система электронного документооборота")
        assert result == "ИТ"
