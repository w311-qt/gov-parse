"""
Root conftest: sets DB_URL env var BEFORE any app.* import,
so that app.db.session.engine binds to a temp SQLite file.
"""
import os
import tempfile
import pathlib

# ── MUST happen before ANY app.* import ──────────────────────────────────────
# Use a PID-unique DB so parallel pytest processes don't conflict.
_pid = os.getpid()
_tmp_db = pathlib.Path(tempfile.gettempdir()) / f"tib_test_{_pid}.db"
os.environ["DB_URL"] = f"sqlite:///{_tmp_db.as_posix()}"
# Override any .env that might point elsewhere
os.environ.setdefault("DADATA_TOKEN", "")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "")
# Ensure tests always use fixture source (avoids real network calls)
os.environ.setdefault("SOURCE", "fixture")
# Neutralize filters so .env REGIONS/KEYWORDS don't leak into tests
# (prefs falls back to settings.*_list, which read these env vars).
os.environ.setdefault("REGIONS", "")
os.environ.setdefault("KEYWORDS", "")
# ─────────────────────────────────────────────────────────────────────────────

import pytest
from sqlalchemy import text

# Now safe to import app modules
from app.db.session import SessionLocal, init_db
from app.db.base import Base
from app.db.session import engine


@pytest.fixture(scope="session", autouse=True)
def _create_tables():
    """Create all tables once per test session."""
    init_db()
    yield


@pytest.fixture(scope="session", autouse=True)
def _isolate_runtime_files(tmp_path_factory):
    """Redirect prefs/digest JSON to a temp dir so the real data/ files don't
    leak filters into tests (env-var neutralization above doesn't cover the
    on-disk runtime_filters.json). Per-test monkeypatch fixtures still override."""
    import app.prefs as prefs_module
    import app.digest_state as ds_module

    d = tmp_path_factory.mktemp("runtime")
    prefs_module._DATA_DIR = d
    prefs_module._PREFS_FILE = d / "runtime_filters.json"
    ds_module._DATA_DIR = d
    ds_module._FILE = d / "digest_state.json"
    yield


@pytest.fixture()
def db():
    """
    Fresh, isolated DB session per test.
    Drops + recreates all tables so each test starts clean.
    """
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@pytest.fixture()
def seeded_db(db):
    """
    DB session pre-seeded with all fixture tenders via MonitoringService.
    Returns the session.
    """
    from app.sources.fixture import FixtureSource
    from app.services.monitoring import MonitoringService

    svc = MonitoringService(FixtureSource(), regions=[], keywords=[])
    svc.ingest(db)
    db.commit()
    return db
