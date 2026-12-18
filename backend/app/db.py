"""Database engine, sessions and table creation.

Nothing connects at import time: callers pass a URL (tests use SQLite) or fall
back to $DATABASE_URL, then to the local docker-compose database.
"""

import logging
import os
import time

from sqlalchemy import create_engine, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, sessionmaker

log = logging.getLogger(__name__)

# 127.0.0.1, not "localhost": on Windows "localhost" tries IPv6 (::1) first, and Docker
# only listens on IPv4 127.0.0.1, so the IPv6 attempt hangs instead of failing.
DEFAULT_DATABASE_URL = "postgresql+psycopg://seatwise:seatwise@127.0.0.1:5432/seatwise"
CONNECT_TIMEOUT_S = 10  # fail with an error instead of waiting forever if the DB is unreachable


class Base(DeclarativeBase):
    pass


def normalize_url(url):
    """Hosts like Neon give postgresql:// (or postgres://); SQLAlchemy needs the psycopg driver named."""
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def make_engine(url=None, **kwargs):
    url = normalize_url(url or os.getenv("DATABASE_URL") or DEFAULT_DATABASE_URL)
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


def init_db(engine, attempts=3, delay_s=3, sleep=time.sleep):
    """Create any missing tables (no migrations in the MVP).

    Retries a few times because a free hosted database (Neon) may still be waking up
    on the first connect.
    """
    from app import models  # noqa: F401  (registers the tables on Base)

    where = engine.url.render_as_string(hide_password=True)
    for attempt in range(1, attempts + 1):
        try:
            Base.metadata.create_all(engine)
            return
        except OperationalError as error:
            reason = _safe_reason(error, engine.url.password)
            if attempt == attempts:
                break
            log.warning("Database not reachable (attempt %d of %d): %s. Retrying in %ss",
                        attempt, attempts, reason, delay_s)
            sleep(delay_s)
    # "from None" drops the original traceback, whose text we can't vouch for; the reason is masked.
    raise RuntimeError(f"Could not connect to the database after {attempts} attempts ({where}): {reason}") from None


def _safe_reason(error, password):
    """First line of the driver's message, with the password masked just in case."""
    lines = str(getattr(error, "orig", None) or error).strip().splitlines()
    text = lines[0] if lines else type(error).__name__
    return text.replace(password, "***") if password else text
