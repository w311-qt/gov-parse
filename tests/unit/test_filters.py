"""Unit tests for app/services/filters.py — со стеммингом и алиасами регионов."""
from datetime import datetime

import pytest
from app.sources.base import RawTender
from app.services.filters import (
    matches_filters, keyword_matches, region_matches,
    matches_profiles, profile_matches, law_matches, date_matches,
)


def _raw(
    region: str | None = "Москва",
    title: str = "Ремонт кровли",
    description: str = "",
    customer: str = "",
) -> RawTender:
    return RawTender(
        tender_number="TEST-001",
        title=title,
        description=description,
        region=region,
        customer=customer,
    )


# ---------------------------------------------------------------------------
# keyword_matches — стемминг и OR-семантика
# ---------------------------------------------------------------------------

class TestKeywordMatches:
    def test_кровля_matches_кровли(self):
        """Ключевое слово «кровля» должно находить «кровли» (ключевой баг)."""
        assert keyword_matches("Ремонт кровли здания", ["кровля"]) is True

    def test_ремонт_matches_ремонта(self):
        assert keyword_matches("капитальный ремонта", ["ремонт"]) is True

    def test_ремонт_matches_ремонтные(self):
        assert keyword_matches("ремонтные работы", ["ремонт"]) is True

    def test_or_semantics_matches_second_keyword(self):
        """OR: достаточно совпадения одного ключевого слова."""
        assert keyword_matches("фасадные работы", ["кровля", "фасад"]) is True

    def test_кровля_does_not_match_кровать(self):
        """Стем «кровл» ≠ стему «кроват» — не должно быть ложного совпадения."""
        assert keyword_matches("замена кровати в палате", ["кровля"]) is False

    def test_empty_keywords_true(self):
        assert keyword_matches("любой текст", []) is True

    def test_empty_text_no_match(self):
        assert keyword_matches("", ["ремонт"]) is False

    def test_exact_match(self):
        assert keyword_matches("поставка оборудования", ["поставка"]) is True

    def test_case_insensitive(self):
        assert keyword_matches("РЕМОНТ КРОВЛИ", ["ремонт"]) is True

    @pytest.mark.parametrize("text, phrase", [
        ("Ремонт дороги", "ремонт дороги"),
        ("Выполнение работ по ремонту автомобильных дорог", "ремонт дороги"),
        ("Поставка бортового камня", "бортовой камень"),
        ("Укладка тротуарных плиток", "тротуарная плитка"),
        ("Поставка плитки 6К7", "плитка 6к7"),
    ])
    def test_phrase_matches_all_words_in_any_form(self, text, phrase):
        assert keyword_matches(text, [phrase]) is True

    @pytest.mark.parametrize("text", ["Ремонт кровли", "Содержание дорог", ""])
    def test_phrase_needs_every_word(self, text):
        assert keyword_matches(text, ["ремонт дороги"]) is False

    def test_blank_keywords_mean_no_filter(self):
        assert keyword_matches("любой текст", [" "]) is True


# ---------------------------------------------------------------------------
# keyword_matches через matches_filters — customer field
# ---------------------------------------------------------------------------

class TestCustomerField:
    def test_keyword_found_in_customer(self):
        """Ключевое слово в поле customer тоже должно давать совпадение."""
        raw = _raw(
            title="Услуги охраны",
            description="",
            customer="Городская больница №5",
        )
        assert matches_filters(raw, regions=[], keywords=["больница"]) is True

    def test_keyword_only_in_title(self):
        raw = _raw(title="Ремонт системы отопления", customer="МУП Горводоканал")
        assert matches_filters(raw, regions=[], keywords=["ремонт"]) is True

    def test_keyword_only_in_description(self):
        raw = _raw(title="Закупка", description="ремонт кровли здания")
        assert matches_filters(raw, regions=[], keywords=["кровля"]) is True


# ---------------------------------------------------------------------------
# region_matches — нормализация и алиасы
# ---------------------------------------------------------------------------

class TestRegionMatches:
    def test_спб_matches_санкт_петербург(self):
        assert region_matches("Санкт-Петербург г", ["СПб"]) is True

    def test_янао_matches_ямало_ненецкий(self):
        assert region_matches("Ямало-Ненецкий автономный округ", ["ЯНАО"]) is True

    def test_якутия_matches_саха(self):
        """EIS показывает «Саха (Якутия) Респ» — фрагмент «якути» должен совпадать."""
        assert region_matches("Саха (Якутия) Респ", ["Якутия"]) is True

    def test_саха_matches_якутия_eis(self):
        assert region_matches("Саха (Якутия) Респ", ["Саха"]) is True

    def test_москва_matches_москва(self):
        assert region_matches("Москва г", ["Москва"]) is True

    def test_москва_not_matches_московская_область(self):
        """«Москва» → фрагмент «москва», которого НЕТ в «московская область»."""
        # «москва» как подстрока встречается в «московская»? Нет — «московская».
        # Дополнительная проверка: пользователь хочет только Москву, не МО.
        assert region_matches("Московская область", ["Москва"]) is False

    def test_московская_область_не_Москва(self):
        """Обратная проверка: «Московская область» не матчит на «Москва»."""
        result = region_matches("Московская область", ["Москва"])
        assert result is False

    def test_подмосковье_matches_московская_область(self):
        assert region_matches("Московская область", ["подмосковье"]) is True

    def test_empty_regions_true(self):
        assert region_matches("Москва", []) is True

    def test_none_region_with_filter_false(self):
        assert region_matches(None, ["Москва"]) is False

    def test_case_insensitive(self):
        assert region_matches("МОСКВА", ["Москва"]) is True

    def test_ё_normalization(self):
        """Регион с «ё» нормализуется через ё→е."""
        assert region_matches("Орёл обл", ["Орел"]) is True

    def test_татарстан(self):
        assert region_matches("Татарстан Респ", ["татарстан"]) is True

    def test_хмао_matches(self):
        assert region_matches("Ханты-Мансийский автономный округ", ["ХМАО"]) is True


# ---------------------------------------------------------------------------
# matches_filters — интеграционные случаи
# ---------------------------------------------------------------------------

class TestMatchesFilters:
    def test_empty_filters_pass_all(self):
        raw = _raw()
        assert matches_filters(raw, regions=[], keywords=[]) is True

    def test_region_include_match(self):
        raw = _raw(region="Москва")
        assert matches_filters(raw, regions=["Москва"], keywords=[]) is True

    def test_region_include_no_match(self):
        raw = _raw(region="Казань")
        assert matches_filters(raw, regions=["Москва"], keywords=[]) is False

    def test_keyword_match_exact(self):
        raw = _raw(title="Поставка компьютерной техники")
        assert matches_filters(raw, regions=[], keywords=["компьютер"]) is True

    def test_keyword_match_inflected(self):
        """«ремонт» находит «Ремонт кровли» (прежде падало)."""
        raw = _raw(title="Ремонт кровли здания")
        assert matches_filters(raw, regions=[], keywords=["кровля"]) is True

    def test_keyword_no_match(self):
        raw = _raw(title="Поставка мебели")
        assert matches_filters(raw, regions=[], keywords=["ремонт"]) is False

    def test_region_and_keyword_both_match(self):
        raw = _raw(region="Санкт-Петербург", title="Клининговые услуги")
        assert matches_filters(raw, regions=["СПб"], keywords=["клининг"]) is True

    def test_region_match_keyword_no_match(self):
        raw = _raw(region="Москва", title="Строительство дороги")
        assert matches_filters(raw, regions=["Москва"], keywords=["клининг"]) is False

    def test_no_region_in_tender(self):
        raw = RawTender(tender_number="T", title="Ремонт", region=None)
        assert matches_filters(raw, regions=["Москва"], keywords=[]) is False

    def test_case_insensitive_region(self):
        raw = _raw(region="МОСКВА")
        assert matches_filters(raw, regions=["Москва"], keywords=[]) is True

    def test_case_insensitive_keyword(self):
        raw = _raw(title="РЕМОНТ кровли")
        assert matches_filters(raw, regions=[], keywords=["ремонт"]) is True


# ---------------------------------------------------------------------------
# law_matches
# ---------------------------------------------------------------------------

class TestLawMatches:
    def test_no_profile_law_passes_any(self):
        assert law_matches("44", None) is True
        assert law_matches(None, None) is True

    def test_law_exact_match(self):
        assert law_matches("44", "44") is True
        assert law_matches("223", "223") is True

    def test_law_mismatch(self):
        assert law_matches("223", "44") is False
        assert law_matches(None, "44") is False


# ---------------------------------------------------------------------------
# Наборы фильтров — ключевая задача: привязка слов к региону
# ---------------------------------------------------------------------------

def _rt(region, title, law=None):
    return RawTender(tender_number="T", title=title, region=region, law=law)


class TestProfiles:
    def test_empty_profiles_pass_all(self):
        assert matches_profiles(_raw(), []) is True

    def test_profile_region_and_keyword_and(self):
        p = {"regions": ["Москва"], "keywords": ["кровля"]}
        assert profile_matches(_rt("Москва", "Ремонт кровли"), p) is True
        assert profile_matches(_rt("Москва", "Поставка мебели"), p) is False
        assert profile_matches(_rt("Казань", "Ремонт кровли"), p) is False

    def test_no_cross_contamination_between_profiles(self):
        """Главный баг: слова из одного набора не должны срабатывать в чужом регионе."""
        profiles = [
            {"regions": ["Москва"], "keywords": ["кровля"]},
            {"regions": ["СПб"], "keywords": ["оборудование"]},
        ]
        # нужное проходит
        assert matches_profiles(_rt("Москва г", "Ремонт кровли"), profiles) is True
        assert matches_profiles(_rt("Санкт-Петербург г", "Поставка оборудования"), profiles) is True
        # перекрёстный мусор НЕ проходит
        assert matches_profiles(_rt("Санкт-Петербург г", "Ремонт кровли"), profiles) is False
        assert matches_profiles(_rt("Москва г", "Поставка оборудования"), profiles) is False

    def test_profile_law_filter(self):
        profiles = [{"regions": [], "keywords": ["ремонт"], "law": "44"}]
        assert matches_profiles(_rt("Москва", "Ремонт", law="44"), profiles) is True
        assert matches_profiles(_rt("Москва", "Ремонт", law="223"), profiles) is False


# ---------------------------------------------------------------------------
# date_matches — окно по дате публикации (последние N дней и/или год)
# ---------------------------------------------------------------------------

class TestDateMatches:
    NOW = datetime(2026, 6, 23, 12, 0)

    def test_no_constraint_passes(self):
        assert date_matches(None) is True
        assert date_matches(datetime(2020, 1, 1)) is True

    def test_missing_date_with_constraint_fails(self):
        assert date_matches(None, days=10, now=self.NOW) is False
        assert date_matches(None, year=2026, now=self.NOW) is False

    def test_within_days(self):
        assert date_matches(datetime(2026, 6, 20), days=10, now=self.NOW) is True

    def test_outside_days(self):
        assert date_matches(datetime(2026, 6, 1), days=10, now=self.NOW) is False

    def test_year_match(self):
        assert date_matches(datetime(2026, 2, 1), year=2026, now=self.NOW) is True

    def test_year_mismatch(self):
        assert date_matches(datetime(2025, 12, 31), year=2026, now=self.NOW) is False

    def test_days_and_year_combined(self):
        # в пределах 10 дней И 2026 года
        assert date_matches(datetime(2026, 6, 20), days=10, year=2026, now=self.NOW) is True
        # в пределах 10 дней, но другой год → провал по году
        assert date_matches(datetime(2025, 6, 20), days=10000, year=2026, now=self.NOW) is False


class TestProfileDateFilter:
    NOW = datetime(2026, 6, 23, 12, 0)

    def _raw_dt(self, dt):
        return RawTender(tender_number="T", title="брусчатка благоустройство",
                         region="Москва", publish_date=dt)

    def test_profile_with_days_and_year(self):
        p = {"keywords": ["брусчатка"], "days": 10, "year": 2026}
        # свежий 2026 — проходит (now по умолчанию; берём заведомо свежую дату)
        # используем date_matches напрямую через profile, но now здесь = datetime.now()
        # поэтому проверяем только логику отсутствия даты и года
        assert profile_matches(
            RawTender(tender_number="T", title="брусчатка", publish_date=None), p
        ) is False  # нет даты при обязательном окне
