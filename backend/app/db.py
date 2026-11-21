"""Database engine, sessions and table creation.

Nothing connects at import time: callers pass a URL (tests use SQLite) or fall
back to $DATABASE_URL, then to the local docker-compose database.
"""

import os

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

# 127.0.0.1, not "localhost": on Windows "localhost" tries IPv6 (::1) first, and Docker
# only listens on IPv4 127.0.0.1, so the IPv6 attempt hangs instead of failing.
DEFAULT_DATABASE_URL = "postgresql+psycopg://seatwise:seatwise@127.0.0.1:5432/seatwise"
CONNECT_TIMEOUT_S = 10  # fail with an error instead of waiting forever if the DB is unreachable


class Base(DeclarativeBase):
    pass


def make_engine(url=None, **kwargs):
    url = url or os.getenv("DATABASE_URL") or DEFAULT_DATABASE_URL
    if url.startswith("postgresql"):
        kwargs["connect_args"] = {"connect_timeout": CONNECT_TIMEOUT_S, **kwargs.get("connect_args", {})}
    engine = create_engine(url, pool_pre_ping=True, **kwargs)
    if engine.dialect.name == "sqlite":
        # SQLite ignores foreign keys unless asked; turn them on to behave like Postgres.
        @event.listens_for(engine, "connect")
        def _enable_foreign_keys(dbapi_connection, _record):
            dbapi_connection.execute("PRAGMA foreign_keys=ON")
    return engine


def make_session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False)


def init_db(engine):
    """Create any missing tables (no migrations in the MVP)."""
    from app import models  # noqa: F401  (registers the tables on Base)

    Base.metadata.create_all(engine)
