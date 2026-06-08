"""Конкурентная разведка: поиск похожих тендеров и ранжирование исполнителей."""
from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.models import Company, Tender, TenderCandidate, TenderParticipation
from app.db.session import get_session
from app.logging_conf import get_logger

logger = get_logger(__name__)

# Минимальное число токенов в заголовке для keyword-матча
_MIN_TOKEN_LEN = 4
# При совпадении по категории считаем «достаточным», если >=2 похожих тендеров
_MIN_CATEGORY_RESULTS = 2


# ---------------------------------------------------------------------------
# Вспомогательные функции
# ---------------------------------------------------------------------------

def _normalize(value: int | float, max_value: int | float) -> float:
    """Min-max нормализация единственного значения: value / max_value, [0,1]."""
    if max_value == 0:
        return 0.0
    return float(value) / float(max_value)


def _title_tokens(title: str) -> set[str]:
    """Возвращает значимые токены заголовка (длина >= _MIN_TOKEN_LEN)."""
    return {t for t in re.split(r"\W+", title.lower()) if len(t) >= _MIN_TOKEN_LEN}


# ---------------------------------------------------------------------------
# find_similar_tenders
# ---------------------------------------------------------------------------

def find_similar_tenders(session: Session, tender: Tender, limit: int = 200) -> list[Tender]:
    """
    Возвращает тендеры, похожие на target (id != tender.id).

    Стратегии (применяются последовательно, результаты объединяются в сет):
    1) Точное совпадение category.
    2) Частичное совпадение category (LIKE '%root%', где root = первый «/»-сегмент).
    3) Keyword-fallback: пересечение значимых токенов заголовка.
    Если суммарно >= _MIN_CATEGORY_RESULTS — возвращаем, иначе продолжаем.
    """
    base_q = session.query(Tender).filter(Tender.id != tender.id)
    found: dict[int, Tender] = {}

    # Шаг 1: точное совпадение категории
    if tender.category:
        for t in base_q.filter(Tender.category == tender.category).limit(limit).all():
            found[t.id] = t
        if len(found) >= _MIN_CATEGORY_RESULTS:
            return list(found.values())[:limit]

        # Шаг 2: расширенное совпадение — корень категории (до первого '/').
        # Ищем тендеры, у которых category содержит наш корень (или наоборот).
        root = tender.category.split("/")[0].strip()
        if root:
            for t in (
                base_q
                .filter(Tender.category.like(f"{root}%"))  # начинается с root
                .limit(limit)
                .all()
            ):
                found[t.id] = t
            if len(found) >= _MIN_CATEGORY_RESULTS:
                return list(found.values())[:limit]

    # Шаг 3: keyword-fallback — загружаем кандидатов и фильтруем в Python
    tokens = _title_tokens(tender.title)
    if tokens:
        for t in base_q.limit(limit * 5).all():
            if t.id not in found and _title_tokens(t.title) & tokens:
                found[t.id] = t

    return list(found.values())[:limit]


# ---------------------------------------------------------------------------
# CandidateScore
# ---------------------------------------------------------------------------

@dataclass
class CandidateScore:
    company_id: int
    score: float
    similar_wins: int
    regional_activity: int
    industry_match: float
    company_activity: int
    reason: str


# ---------------------------------------------------------------------------
# score_candidates
# ---------------------------------------------------------------------------

def score_candidates(session: Session, tender: Tender) -> list[CandidateScore]:
    """
    Вычисляет рейтинг компаний-кандидатов для тендера.

    Формула: Score = 0.40·sw_n + 0.30·ra_n + 0.20·industry_match + 0.10·ca_n
    где каждый компонент нормирован min-max по пулу кандидатов.
    """
    similar = find_similar_tenders(session, tender)
    if not similar:
        logger.debug("Нет похожих тендеров для tender_id=%s", tender.id)
        return []

    similar_ids = [t.id for t in similar]

    # --- Пул кандидатов: компании, участвовавшие хоть в одном похожем тендере ---
    candidate_ids_q = (
        session.query(TenderParticipation.company_id)
        .filter(TenderParticipation.tender_id.in_(similar_ids))
        .distinct()
    )
    candidate_ids = [row[0] for row in candidate_ids_q]

    if not candidate_ids:
        return []

    # --- similar_wins: число побед компании в похожих тендерах (batch-запрос) ---
    wins_q = (
        session.query(
            TenderParticipation.company_id,
            func.count(TenderParticipation.id).label("wins"),
        )
        .filter(
            TenderParticipation.company_id.in_(candidate_ids),
            TenderParticipation.tender_id.in_(similar_ids),
            TenderParticipation.is_winner == True,  # noqa: E712
        )
        .group_by(TenderParticipation.company_id)
    )
    wins_map: dict[int, int] = {row.company_id: row.wins for row in wins_q}

    # --- regional_activity: участия компании в тендерах целевого региона ---
    if tender.region:
        regional_q = (
            session.query(
                TenderParticipation.company_id,
                func.count(TenderParticipation.id).label("cnt"),
            )
            .join(Tender, Tender.id == TenderParticipation.tender_id)
            .filter(
                TenderParticipation.company_id.in_(candidate_ids),
                Tender.region == tender.region,
            )
            .group_by(TenderParticipation.company_id)
        )
        regional_map: dict[int, int] = {row.company_id: row.cnt for row in regional_q}
    else:
        regional_map = {}

    # --- company_activity: всего участий компании ---
    activity_q = (
        session.query(
            TenderParticipation.company_id,
            func.count(TenderParticipation.id).label("cnt"),
        )
        .filter(TenderParticipation.company_id.in_(candidate_ids))
        .group_by(TenderParticipation.company_id)
    )
    activity_map: dict[int, int] = {row.company_id: row.cnt for row in activity_q}

    # --- industry_match: доля участий компании в тендерах целевой категории ---
    if tender.category:
        # Всего участий компаний из пула (уже в activity_map)
        # Участий в тендерах нужной категории:
        cat_q = (
            session.query(
                TenderParticipation.company_id,
                func.count(TenderParticipation.id).label("cnt"),
            )
            .join(Tender, Tender.id == TenderParticipation.tender_id)
            .filter(
                TenderParticipation.company_id.in_(candidate_ids),
                Tender.category == tender.category,
            )
            .group_by(TenderParticipation.company_id)
        )
        cat_map: dict[int, int] = {row.company_id: row.cnt for row in cat_q}
    else:
        cat_map = {}

    # --- Собираем RAW-сигналы ---
    raw: list[tuple[int, int, int, float, int]] = []
    for cid in candidate_ids:
        sw = wins_map.get(cid, 0)
        ra = regional_map.get(cid, 0)
        ca = activity_map.get(cid, 0)
        cat_count = cat_map.get(cid, 0)
        # industry_match — уже [0,1]; делим на полное число участий
        im = (cat_count / ca) if (ca > 0 and tender.category) else 0.0
        raw.append((cid, sw, ra, im, ca))

    # --- Нормализация ---
    max_sw = max((r[1] for r in raw), default=0)
    max_ra = max((r[2] for r in raw), default=0)
    max_ca = max((r[4] for r in raw), default=0)

    results: list[CandidateScore] = []
    for cid, sw, ra, im, ca in raw:
        sw_n = _normalize(sw, max_sw)
        ra_n = _normalize(ra, max_ra)
        ca_n = _normalize(ca, max_ca)

        score = round(0.40 * sw_n + 0.30 * ra_n + 0.20 * im + 0.10 * ca_n, 4)

        reason = (
            f"Победы в похожих закупках: {sw}; "
            f"активность в регионе: {ra}; "
            f"профиль совпадает ({int(im * 100)}%); "
            f"всего участий: {ca}"
        )
        results.append(CandidateScore(
            company_id=cid,
            score=score,
            similar_wins=sw,
            regional_activity=ra,
            industry_match=round(im, 4),
            company_activity=ca,
            reason=reason,
        ))

    # Сортировка: сначала по score убыв., потом по company_activity убыв.
    results.sort(key=lambda c: (-c.score, -c.company_activity))
    return results


# ---------------------------------------------------------------------------
# build_candidates
# ---------------------------------------------------------------------------

def build_candidates(
    session: Session,
    tender: Tender,
    top_n: int = 5,
) -> list[TenderCandidate]:
    """
    Вычисляет рейтинг, сохраняет (upsert) TenderCandidate, возвращает top_n объектов.
    """
    scores = score_candidates(session, tender)
    top = [c for c in scores if c.score > 0][:top_n]

    persisted: list[TenderCandidate] = []
    for cs in top:
        existing = (
            session.query(TenderCandidate)
            .filter_by(tender_id=tender.id, company_id=cs.company_id)
            .first()
        )
        if existing:
            existing.score = cs.score
            existing.reason = cs.reason
            persisted.append(existing)
        else:
            tc = TenderCandidate(
                tender_id=tender.id,
                company_id=cs.company_id,
                score=cs.score,
                reason=cs.reason,
            )
            session.add(tc)
            session.flush()
            persisted.append(tc)

    persisted.sort(key=lambda tc: -tc.score)
    return persisted


# ---------------------------------------------------------------------------
# analyze_competitors
# ---------------------------------------------------------------------------

def analyze_competitors(tender_id: int, top_n: int = 5) -> list[dict]:
    """
    Convenience-функция: открывает сессию, запускает полный пайплайн,
    возвращает plain-dict список {company_id, company_name, inn, score, reason}.
    """
    with get_session() as session:
        tender = session.get(Tender, tender_id)
        if tender is None:
            logger.warning("Тендер id=%s не найден", tender_id)
            return []

        candidates = build_candidates(session, tender, top_n=top_n)
        if not candidates:
            return []

        # Резолвим компании одним запросом
        company_ids = [tc.company_id for tc in candidates]
        companies = {
            c.id: c
            for c in session.query(Company).filter(Company.id.in_(company_ids))
        }

        return [
            {
                "company_id": tc.company_id,
                "company_name": companies[tc.company_id].name if tc.company_id in companies else "?",
                "inn": companies[tc.company_id].inn if tc.company_id in companies else None,
                "score": tc.score,
                "reason": tc.reason,
            }
            for tc in candidates
        ]
