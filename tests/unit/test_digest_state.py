"""Unit-тесты app/digest_state.py — изолированный tmp-файл."""
import pytest
import app.digest_state as ds


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(ds, "_DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(ds, "_FILE", tmp_path / "data" / "digest_state.json")
    yield


def test_default_zero():
    assert ds.get_last_seen(123) == 0


def test_set_and_get():
    ds.set_last_seen(123, 42)
    assert ds.get_last_seen(123) == 42


def test_per_user_isolation():
    ds.set_last_seen(1, 10)
    ds.set_last_seen(2, 20)
    assert ds.get_last_seen(1) == 10
    assert ds.get_last_seen(2) == 20


def test_overwrite():
    ds.set_last_seen(1, 5)
    ds.set_last_seen(1, 9)
    assert ds.get_last_seen(1) == 9


def test_malformed_file_fallback():
    (ds._FILE).parent.mkdir(parents=True, exist_ok=True)
    ds._FILE.write_text("{bad json", encoding="utf-8")
    assert ds.get_last_seen(1) == 0


def test_kind_isolated_from_default():
    """Лента 'done' имеет отдельную отметку, не пересекаясь с основной."""
    ds.set_last_seen(1, 100)            # основная (kind="")
    ds.set_last_seen(1, 5, kind="done")
    assert ds.get_last_seen(1) == 100
    assert ds.get_last_seen(1, kind="done") == 5


def test_default_kind_matches_legacy_key():
    """kind='' пишет под старым ключом (совместимость отметок /digest)."""
    ds.set_last_seen(7, 42)
    assert ds._load()["7"] == 42
