"""Фабрика источников тендеров: возвращает TenderSource по конфигурации."""
import logging

from app.sources.base import TenderSource

logger = logging.getLogger(__name__)

# Защитный предел: не больше скольких отдельных поисков ЕИС за один опрос
# (по одному на ключевое слово). Защита от чрезмерной нагрузки при многих словах.
_MAX_SEARCHES = 20


def build_history_source() -> TenderSource:
    """
    Создаёт EisContractsSearchSource для исторического ингеста контрактов.

    search_string = settings.history_search_string или keywords; fz44/fz223/max — из настроек.
    """
    from app.config import settings
    from app.sources.eis.portal import EisContractsSearchSource, MultiSearchContractsSource
    from app import prefs

    # Слова пользователей определяют, какие контракты тянем для базы исполнителей.
    user_keywords = prefs.get_search_queries()[:_MAX_SEARCHES]
    if user_keywords:
        search_strings = user_keywords
    else:
        base = (
            settings.history_search_string.strip()
            or " ".join(settings.keyword_list)
            or None
        )
        search_strings = [base]

    date_from = prefs.get_search_date_from()

    if len(search_strings) == 1:
        src: TenderSource = EisContractsSearchSource(
            search_string=search_strings[0],
            fz44=settings.history_fz44,
            fz223=settings.history_fz223,
            max_results=settings.history_max_results,
            date_from=date_from,
        )
    else:
        src = MultiSearchContractsSource(
            search_strings=search_strings,
            fz44=settings.history_fz44,
            fz223=settings.history_fz223,
            max_results=settings.history_max_results,
            date_from=date_from,
        )
    logger.info(
        "build_history_source: %s (searches=%r, fz44=%s, fz223=%s, max=%d)",
        type(src).__name__, search_strings, settings.history_fz44,
        settings.history_fz223, settings.history_max_results,
    )
    return src


def build_source() -> TenderSource:
    """
    Создаёт и возвращает TenderSource согласно настройке settings.source.

    Поддерживаемые значения settings.source:
        "eis_notices"   — EisNoticesSource (мониторинговый фид извещений ЕИС)
        "eis_contracts" — EisPortalSource (карточки контрактов по номерам)
        "gosplan"       — GosPlanSource (REST API GosPlan, запросы из наборов пользователей)
        всё остальное   — FixtureSource (фикстуры, безопасный режим по умолчанию)
    """
    from app.config import settings

    source_name = (settings.source or "fixture").strip().lower()

    if source_name == "eis_notices":
        from app.sources.eis.portal import EisNoticesSource, MultiSearchNoticesSource
        from app import prefs

        # Источник ключевых слов: объединение наборов ВСЕХ пользователей.
        # Каждое слово — отдельный поиск ЕИС, чтобы слова юзеров реально дёргали
        # выдачу, а не только фильтровали готовый пул. Откат — на .env.
        user_keywords = prefs.get_search_queries()[:_MAX_SEARCHES]
        if user_keywords:
            search_strings = user_keywords
        else:
            base = settings.eis_search_string.strip() or " ".join(settings.keyword_list) or None
            search_strings = [base]

        date_from = prefs.get_search_date_from()

        if len(search_strings) == 1:
            src: TenderSource = EisNoticesSource(
                search_string=search_strings[0],
                fz44=settings.eis_fz44,
                fz223=settings.eis_fz223,
                max_results=settings.eis_max_results,
                date_from=date_from,
            )
        else:
            src = MultiSearchNoticesSource(
                search_strings=search_strings,
                fz44=settings.eis_fz44,
                fz223=settings.eis_fz223,
                max_results=settings.eis_max_results,
                date_from=date_from,
            )
        logger.info(
            "build_source: %s (searches=%r, fz44=%s, fz223=%s, max=%d)",
            type(src).__name__, search_strings, settings.eis_fz44,
            settings.eis_fz223, settings.eis_max_results,
        )
        return src

    if source_name == "gosplan":
        from datetime import datetime
        from app import prefs
        from app.sources.gosplan import GosPlanSource, region_codes

        queries = prefs.get_gosplan_queries()[:_MAX_SEARCHES]
        if not queries:
            codes = region_codes(settings.region_list) if settings.region_list else []
            if codes:
                queries = [{"region": codes}]
            else:
                queries = [{"object_info": k} for k in settings.keyword_list[:_MAX_SEARCHES] if len(k) >= 3]
            queries = queries or [{}]

        date_from = prefs.get_search_date_from()
        if date_from:
            date_from = datetime.strptime(date_from, "%d.%m.%Y").date().isoformat()

        src = GosPlanSource(
            queries=queries,
            fz44=settings.eis_fz44,
            fz223=settings.eis_fz223,
            max_results=settings.gosplan_max_results,
            date_from=date_from,
            base_url=settings.gosplan_base_url,
            api_key=settings.gosplan_api_key,
        )
        logger.info("build_source: GosPlanSource (queries=%r, date_from=%s)", queries, date_from)
        return src

    if source_name == "eis_contracts":
        from app.sources.eis.portal import EisPortalSource

        src = EisPortalSource(reestr_numbers=settings.reestr_number_list)
        logger.info(
            "build_source: EisPortalSource (reestr_numbers=%r)",
            settings.reestr_number_list,
        )
        return src

    # По умолчанию — фикстуры
    from app.sources.fixture import FixtureSource

    src = FixtureSource()
    logger.info("build_source: FixtureSource (source=%r)", source_name)
    return src
