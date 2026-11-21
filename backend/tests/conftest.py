"""Shared database fixtures.

By default tests use an in-memory SQLite database (no Docker needed).
Set TEST_DATABASE_URL to run them against real Postgres instead, e.g.
postgresql+psycopg://seatwise:seatwise@127.0.0.1:5432/seatwise_test
"""

import os

import pytest
from sqlalchemy.engine import make_url
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401  (registers tables for drop_all)
from app.db import Base, init_db, make_engine, make_session_factory


@pytest.fixture
def engine():
    url = os.getenv("TEST_DATABASE_URL")
    if url:
        # Safety: every test wipes its tables, so never point this at a real database.
        if not (make_url(url).database or "").endswith("_test"):
            pytest.exit("TEST_DATABASE_URL must point at a *_test database", returncode=2)
        eng = make_engine(url)
        Base.metadata.drop_all(eng)
    else:
        # StaticPool: one shared connection, so the in-memory database survives across sessions.
        eng = make_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    init_db(eng)
    yield eng
    eng.dispose()


@pytest.fixture
def session(engine):
    s = make_session_factory(engine)()
    yield s
    s.close()
