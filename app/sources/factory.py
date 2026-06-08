"""Фабрика источников тендеров: возвращает TenderSource по конфигурации."""
import logging

from app.sources.base import TenderSource

logger = logging.getLogger(__name__)


def build_history_source() -> TenderSource:
    """
    Создаёт EisContractsSearchSource для исторического ингеста контрактов.

    search_string = settings.history_search_string или keywords; fz44/fz223/max — из настроек.
    """
    from app.config import settings
    from app.sources.eis.portal import EisContractsSearchSource

    search_string = (
        settings.history_search_string.strip()
        or " ".join(settings.keyword_list)
        or None
    )
    src: TenderSource = EisContractsSearchSource(
        search_string=search_string,
        fz44=settings.history_fz44,
        fz223=settings.history_fz223,
        max_results=settings.history_max_results,
    )
    logger.info(
        "build_history_source: EisContractsSearchSource (search=%r, fz44=%s, fz223=%s, max=%d)",
        search_string, settings.history_fz44, settings.history_fz223, settings.history_max_results,
    )
    return src


def build_source() -> TenderSource:
    """
    Создаёт и возвращает TenderSource согласно настройке settings.source.

    Поддерживаемые значения settings.source:
        "eis_notices"   — EisNoticesSource (мониторинговый фид извещений ЕИС)
        "eis_contracts" — EisPortalSource (карточки контрактов по номерам)
        всё остальное   — FixtureSource (фикстуры, безопасный режим по умолчанию)
    """
    from app.config import settings

    source_name = (settings.source or "fixture").strip().lower()

    if source_name == "eis_notices":
        from app.sources.eis.portal import EisNoticesSource

        search_string = (
            settings.eis_search_string.strip()
            or " ".join(settings.keyword_list)
            or None
        )
        src: TenderSource = EisNoticesSource(
            search_string=search_string,
            fz44=settings.eis_fz44,
            fz223=settings.eis_fz223,
            max_results=settings.eis_max_results,
        )
        logger.info(
            "build_source: EisNoticesSource (search=%r, fz44=%s, fz223=%s, max=%d)",
            search_string, settings.eis_fz44, settings.eis_fz223, settings.eis_max_results,
        )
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
