import base64
import hashlib
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.db import models as _models  # noqa: F401
from app.db.session import Base, get_db
from app.main import app


@pytest.fixture()
def test_db_engine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "test_taxpilot.db"
    db_url = f"sqlite:///{db_path}"
    test_master_key = base64.urlsafe_b64encode(hashlib.sha256(b"test-master-key").digest()).decode("ascii")

    monkeypatch.setenv("TAXPILOT_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("JWT_SECRET_KEY", "test-jwt-secret-key-at-least-32-bytes-long")
    monkeypatch.setenv("TAXPILOT_MASTER_KEY", test_master_key)
    monkeypatch.setenv("VAULT_DIR", str(tmp_path / "vault"))
    monkeypatch.setenv("EXPORTS_DIR", str(tmp_path / "exports"))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()

    engine = create_engine(db_url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _pragmas(conn, _rec):
        cur = conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL;")
        cur.execute("PRAGMA foreign_keys=ON;")
        cur.close()

    Base.metadata.create_all(bind=engine)
    yield engine, db_path
    engine.dispose()
    get_settings.cache_clear()


@pytest.fixture()
def db_session(test_db_engine):
    engine, _ = test_db_engine
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = TestingSession()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(test_db_engine):
    engine, db_path = test_db_engine
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def _override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as tc:
        tc.test_db_path = db_path  # type: ignore[attr-defined]
        yield tc
    app.dependency_overrides.clear()
