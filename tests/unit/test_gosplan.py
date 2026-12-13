"""Unit tests for GosPlanSource, prefs.get_gosplan_queries and the gosplan factory branch."""
import logging

import httpx
import pytest

import app.config as config_module
import app.prefs as prefs_module
from app.services.monitoring import MonitoringService
from app.sources import gosplan
from app.sources.base import RawTender
from app.sources.factory import build_source
from app.sources.gosplan import GosPlanSource, region_codes


@pytest.fixture(autouse=True)
def isolated_prefs(tmp_path, monkeypatch):
    monkeypatch.setattr(prefs_module, "_DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(prefs_module, "_PREFS_FILE", tmp_path / "data" / "runtime_filters.json")


@pytest.fixture
def sleeps(monkeypatch):
    calls = []
    monkeypatch.setattr(gosplan.time, "sleep", calls.append)
    return calls


def make(handler, queries=({},), **kw):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return GosPlanSource(list(queries), client=client, **kw)


def item(n, **kw):
    return {"purchase_number": n, "object_info": f"t{n}", **kw}


def test_mapping_44_and_223():
    def handler(req):
        if req.url.path == "/fz44/purchases":
            return httpx.Response(200, json=[item(
                "1", max_price=1500.5, published_at="2026-12-11T16:10:15.354000", region=89,
                stage=1, purchase_type="epNotificationEF2020", owners=["7701"])])
        return httpx.Response(200, json=[item("2", region=77, stage=3, customer="7702",
                                              purchase_type="unknown")])

    a, b = list(make(handler).fetch())
    assert (a.law, a.region, a.customer, a.budget, a.status) == (
        "44", "Ямало-Ненецкий автономный округ", "ИНН 7701", 1500.5, "Подача заявок")
    assert a.publish_date.year == 2026
    assert a.source_url.endswith("/epz/order/notice/ea20/view/common-info.html?regNumber=1")
    assert (b.law, b.region, b.customer, b.status) == ("223", "Москва", "ИНН 7702", "Закупка завершена")
    assert b.source_url.endswith("searchString=2")


def test_nulls_and_malformed_item():
    def handler(req):
        return httpx.Response(200, json=[{"purchase_number": "1"}, {"object_info": "no number"}, "bad"])

    raws = list(make(handler, fz223=False).fetch())
    assert len(raws) == 1
    r = raws[0]
    assert (r.title, r.region, r.customer, r.budget, r.status, r.publish_date) == ("", None, None, None, None, None)


def test_region_codes():
    assert region_codes(["ЯНАО"]) == [89]
    assert region_codes(["Москва"]) == [77]


def test_pagination_and_max_results():
    seen = []

    def handler(req):
        p = req.url.params
        seen.append((int(p["limit"]), int(p["skip"])))
        return httpx.Response(200, json=[item(f"{p['skip']}_{i}") for i in range(int(p["limit"]))])

    raws = list(make(handler, fz223=False, max_results=250).fetch())
    assert len(raws) == 250
    assert seen == [(100, 0), (100, 100), (50, 200)]


def test_short_page_stops():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(200, json=[item("1")])

    assert len(list(make(handler, fz223=False).fetch())) == 1
    assert len(calls) == 1


def test_dedupe_across_queries_and_params():
    params = []

    def handler(req):
        params.append(req.url.params)
        return httpx.Response(200, json=[item("1")])

    src = make(handler, queries=[{"region": [89, 77]}, {"object_info": "кровля"}],
               fz223=False, date_from="2026-12-01")
    assert len(list(src.fetch())) == 1
    assert params[0].get_list("region") == ["89", "77"]
    assert params[1]["object_info"] == "кровля"
    assert params[0]["published_after"] == "2026-12-01"


def test_429_retry_then_success(sleeps):
    n = []

    def handler(req):
        n.append(1)
        if len(n) < 3:
            return httpx.Response(429, headers={"Retry-After": "5"})
        return httpx.Response(200, json=[item("1")])

    assert len(list(make(handler, fz223=False).fetch())) == 1
    assert sleeps == [6, 6]


def test_429_exhaustion_logged_as_error(sleeps, caplog):
    src = make(lambda req: httpx.Response(429), fz223=False)
    with caplog.at_level(logging.ERROR):
        assert list(src.fetch()) == []
    assert any(r.levelno == logging.ERROR and "429" in r.getMessage() for r in caplog.records)
    assert sleeps == [31] * 7


def test_failed_query_does_not_stop_others(caplog):
    def handler(req):
        if req.url.params.get("object_info") == "bad":
            return httpx.Response(500)
        return httpx.Response(200, json=[item("1")])

    src = make(handler, queries=[{"object_info": "bad"}, {"object_info": "ok"}], fz223=False)
    with caplog.at_level(logging.ERROR):
        assert [r.tender_number for r in src.fetch()] == ["1"]
    assert any(r.levelno == logging.ERROR for r in caplog.records)


@pytest.mark.parametrize("key,expected", [("secret", "secret"), ("", None)])
def test_apikey_header(key, expected):
    got = []

    def handler(req):
        got.append(req.headers.get("apikey"))
        return httpx.Response(200, json=[])

    list(make(handler, fz223=False, api_key=key).fetch())
    assert got == [expected]


class TestGosplanQueries:
    def test_empty(self):
        assert prefs_module.get_gosplan_queries() == []

    def test_regions_merged_words_separate(self):
        prefs_module.add_profile(1, "A", regions=["ЯНАО"], keywords=["кровля"])
        prefs_module.add_profile(2, "B", regions=["Москва", "ЯНАО"])
        prefs_module.add_profile(3, "C", keywords=["мебель", "ик", "мебель"])
        prefs_module.add_profile(4, "D", regions=["Нигде"], keywords=["ремонт"])
        assert prefs_module.get_gosplan_queries() == [
            {"region": [77, 89]},
            {"object_info": "мебель"}, {"object_info": "ремонт"},
        ]

    def test_only_words(self):
        prefs_module.add_profile(1, "A", keywords=["кровля"])
        assert prefs_module.get_gosplan_queries() == [{"object_info": "кровля"}]


class TestFactory:
    @pytest.fixture(autouse=True)
    def _source(self, monkeypatch):
        s = config_module.settings
        monkeypatch.setattr(s, "source", "gosplan")
        monkeypatch.setattr(s, "regions", "")
        monkeypatch.setattr(s, "keywords", "")

    def test_user_queries_and_date(self):
        prefs_module.add_profile(1, "A", regions=["Москва"], days=7)
        src = build_source()
        assert isinstance(src, GosPlanSource)
        assert src._queries == [{"region": [77]}]
        assert len(src._date_from) == 10 and src._date_from[4] == "-"

    def test_fallback_settings_region(self, monkeypatch):
        monkeypatch.setattr(config_module.settings, "regions", "ЯНАО")
        assert build_source()._queries == [{"region": [89]}]

    def test_fallback_settings_keywords(self, monkeypatch):
        monkeypatch.setattr(config_module.settings, "keywords", "кровля,мебель")
        assert build_source()._queries == [{"object_info": "кровля"}, {"object_info": "мебель"}]

    def test_fallback_empty_query(self):
        assert build_source()._queries == [{}]


def test_ingest_with_raws(db):
    svc = MonitoringService(make(lambda req: 1 / 0), profiles=[])  # fetch не вызывается
    res = svc.ingest(db, [RawTender(tender_number="GP1", title="t")])
    assert res.new == 1


def test_company_site_is_visited_once_per_cycle(monkeypatch):
    """Одна компания-кандидат у многих тендеров → discovery один раз за цикл."""
    from types import SimpleNamespace as NS
    from app import pipeline

    monkeypatch.setattr(pipeline, "ensure_category", lambda *a: None)
    monkeypatch.setattr(pipeline, "build_candidates", lambda *a, **k: [NS(company=NS(id=7))])
    visited: list[int] = []
    discovery = NS(discover=lambda s, c: visited.append(c.id) or NS(found=2))
    done: set[int] = set()
    found = [
        pipeline.process_tender(None, NS(id=i, tender_number=str(i)), discovery, done).contacts_found
        for i in (1, 2)
    ]
    assert visited == [7]
    assert found == [2, 0]
