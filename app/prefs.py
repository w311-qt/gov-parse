"""Персональные фильтры пользователей (наборы) в JSON-файле.

Каждый пользователь имеет свой список «наборов» (профилей подписки). Набор:
    {"name": str, "regions": [str], "keywords": [str], "law": "44"|"223"|None}

Тендер показывается пользователю, если совпал хотя бы с ОДНИМ его набором
(OR между наборами), а внутри набора регион И слова И закон совпадают (AND).
Пустой список наборов у пользователя = «показывать всё».

Хранилище: {"users": {"<user_id>": [ {набор}, ... ]}}.
Фоновый сбор (pipeline) фильтрацию по пользователям не делает — он складывает в
БД широкий пул, а персональная фильтрация происходит при выдаче. Для построения
поискового запроса/истории используется объединение слов всех пользователей.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from app.config import settings

logger = logging.getLogger(__name__)

_DATA_DIR = Path("data")
_PREFS_FILE = _DATA_DIR / "runtime_filters.json"

LAW_CHOICES = (None, "44", "223")  # цикл переключения закона в наборе


def _load() -> dict:
    try:
        if _PREFS_FILE.exists():
            text = _PREFS_FILE.read_text(encoding="utf-8").strip()
            if text:
                return json.loads(text)
    except Exception as exc:
        logger.warning("Не удалось прочитать %s: %s — используются defaults", _PREFS_FILE, exc)
    return {}


def _save_users(users: dict[str, list[dict]]) -> None:
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    _PREFS_FILE.write_text(
        json.dumps({"users": users}, ensure_ascii=False), encoding="utf-8"
    )


def _coerce_pos_int(value) -> int | None:
    """int > 0 из int/строки, иначе None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and value > 0:
        return value
    if isinstance(value, str) and value.strip().isdigit():
        n = int(value.strip())
        return n if n > 0 else None
    return None


def _norm_profile(p: dict) -> dict:
    """Приводит набор к каноническому виду.

    Базовые ключи (name/regions/keywords/law) есть всегда. Опциональные
    (search_terms/days/year) добавляются ТОЛЬКО когда заданы — чтобы не менять
    форму «обычных» наборов и сохранять обратную совместимость.
    """
    law = p.get("law")
    prof: dict = {
        "name": (p.get("name") or "Без названия").strip(),
        "regions": [str(x).strip() for x in (p.get("regions") or []) if str(x).strip()],
        "keywords": [str(x).strip() for x in (p.get("keywords") or []) if str(x).strip()],
        "law": law if law in ("44", "223") else None,
    }
    # search_terms — доп. строки для поиска по ЕИС, НЕ участвуют в фильтрации
    # (виды работ, где встречается материал: «благоустройство», «ремонт дороги»).
    search_terms = [str(x).strip() for x in (p.get("search_terms") or []) if str(x).strip()]
    if search_terms:
        prof["search_terms"] = search_terms
    days = _coerce_pos_int(p.get("days"))
    if days is not None:
        prof["days"] = days
    year = _coerce_pos_int(p.get("year"))
    if year is not None:
        prof["year"] = year
    return prof


def _all_users() -> dict[str, list[dict]]:
    """Все пользователи → их наборы. Мигрирует старые схемы на лету.

    Миграция:
      - {"users": {...}}            — уже новая схема;
      - {"profiles": [...]}         — общий набор → отдаётся всем админам;
      - {"regions": [], "keywords": []} — старая плоская → один набор всем админам.
    """
    data = _load()
    raw_users = data.get("users")
    if isinstance(raw_users, dict):
        return {
            str(uid): [_norm_profile(p) for p in profs if isinstance(p, dict)]
            for uid, profs in raw_users.items()
        }

    # --- миграция со старой «общей» схемы ---
    old_profiles = data.get("profiles")
    if isinstance(old_profiles, list):
        profs = [_norm_profile(p) for p in old_profiles if isinstance(p, dict)]
    elif data.get("regions") or data.get("keywords"):
        profs = [_norm_profile({
            "name": "Основной",
            "regions": data.get("regions", []),
            "keywords": data.get("keywords", []),
        })]
    else:
        profs = []

    if not profs:
        return {}
    # отдаём прежний общий фильтр всем администраторам, чтобы они его не потеряли
    return {str(a): [dict(p) for p in profs] for a in settings.admin_ids}


# ---------------------------------------------------------------------------
# Персональный API (используется ботом)
# ---------------------------------------------------------------------------

def get_user_profiles(user_id: int) -> list[dict]:
    """Наборы конкретного пользователя ([] = показывать всё)."""
    return _all_users().get(str(user_id), [])


def set_user_profiles(user_id: int, profiles: list[dict]) -> None:
    users = _all_users()
    users[str(user_id)] = [_norm_profile(p) for p in profiles]
    _save_users(users)


def add_profile(user_id: int, name: str, regions: list[str] | None = None,
                keywords: list[str] | None = None, law: str | None = None,
                search_terms: list[str] | None = None,
                days: int | None = None, year: int | None = None) -> None:
    profiles = get_user_profiles(user_id)
    profiles.append(_norm_profile({
        "name": name, "regions": regions or [], "keywords": keywords or [], "law": law,
        "search_terms": search_terms or [], "days": days, "year": year,
    }))
    set_user_profiles(user_id, profiles)


def update_profile(user_id: int, index: int, **fields) -> None:
    profiles = get_user_profiles(user_id)
    if not (0 <= index < len(profiles)):
        return
    profiles[index].update(fields)
    set_user_profiles(user_id, profiles)


def delete_profile(user_id: int, index: int) -> None:
    profiles = get_user_profiles(user_id)
    if 0 <= index < len(profiles):
        profiles.pop(index)
        set_user_profiles(user_id, profiles)


def cycle_law(user_id: int, index: int) -> None:
    """Переключает закон набора по кругу: нет → 44 → 223 → нет."""
    profiles = get_user_profiles(user_id)
    if not (0 <= index < len(profiles)):
        return
    cur = profiles[index].get("law")
    nxt = LAW_CHOICES[(LAW_CHOICES.index(cur) + 1) % len(LAW_CHOICES)]
    profiles[index]["law"] = nxt
    set_user_profiles(user_id, profiles)


# ---------------------------------------------------------------------------
# Глобальные хелперы (для фонового сбора: широкий пул и история)
# ---------------------------------------------------------------------------

def _union(field: str) -> list[str]:
    seen: list[str] = []
    for profs in _all_users().values():
        for p in profs:
            for v in p.get(field, []):
                if v not in seen:
                    seen.append(v)
    return seen


def get_all_keywords() -> list[str]:
    """Объединение ключевых слов всех пользователей (для истории/поиска)."""
    return _union("keywords")


def get_all_regions() -> list[str]:
    """Объединение регионов всех пользователей."""
    return _union("regions")


def get_search_queries() -> list[str]:
    """Поисковые строки для ЕИС из наборов всех пользователей.

    Для каждого набора комбинирует слово × регион («ремонт дороги» + ЯНАО →
    «ремонт дороги ямало-ненец»), чтобы редкие регионы реально попадали в
    выдачу портала, а не отсеивались уже после загрузки. Без региона — просто
    слово; только регион без слов — поиск по региону. Дубли убираются, порядок
    сохраняется. Набор без слов и региона пропускается (он и так «ловит всё»).
    """
    from app.services.filters import region_search_term

    queries: list[str] = []

    def _add(q: str) -> None:
        q = q.strip()
        if q and q not in queries:
            queries.append(q)

    for profs in _all_users().values():
        for p in profs:
            # search_terms (виды работ) добавляем к словам ТОЛЬКО для запросов к
            # ЕИС: они расширяют охват кандидатов, но не участвуют в фильтрации.
            keywords = list(p.get("keywords", [])) + list(p.get("search_terms", []))
            regions = [region_search_term(r) for r in p.get("regions", [])]
            if keywords and regions:
                for k in keywords:
                    for r in regions:
                        _add(f"{k} {r}")
            elif keywords:
                for k in keywords:
                    _add(k)
            elif regions:
                for r in regions:
                    _add(r)
    return queries


def get_search_date_from() -> str | None:
    """Нижняя граница даты (dd.mm.yyyy) для предварительного сужения выдачи ЕИС.

    Берёт самое широкое окно среди наборов всех пользователей. Возвращает None,
    если хотя бы один набор без ограничения по дате (тогда сужать общий запрос
    нельзя — иначе потеряем тендеры для такого набора). Клиентская фильтрация
    по дате в profile_matches остаётся гарантией точности в любом случае.
    """
    from datetime import datetime, timedelta

    profs = [p for profs in _all_users().values() for p in profs]
    if not profs:
        return None
    max_days = 0
    for p in profs:
        d = p.get("days")
        if not d:
            return None  # есть набор без окна по дате — не сужаем общий запрос
        max_days = max(max_days, int(d))
    if max_days <= 0:
        return None
    return (datetime.now() - timedelta(days=max_days)).strftime("%d.%m.%Y")


def get_gosplan_queries() -> list[dict]:
    """Запросы для GosPlan API из наборов всех пользователей.

    Наборы с регионами сливаются в ОДИН запрос по кодам регионов (слова потом
    фильтруются при выдаче); наборы без регионов (или с нераспознанными) — по
    запросу object_info на каждое слово (API требует >= 3 символов).
    """
    from app.sources.gosplan import region_codes

    codes: set[int] = set()
    words: list[str] = []
    for profs in _all_users().values():
        for p in profs:
            found = region_codes(p["regions"]) if p.get("regions") else []
            if found:
                codes.update(found)
                continue
            for k in p.get("keywords", []):
                if len(k) >= 3 and k not in words:
                    words.append(k)
    return ([{"region": sorted(codes)}] if codes else []) + [{"object_info": k} for k in words]
