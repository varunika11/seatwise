import pytest
from sqlalchemy import inspect
from sqlalchemy.exc import OperationalError

from app import db
from app.db import Base, init_db, make_engine, normalize_url


@pytest.mark.parametrize("given, expected", [
    ("postgresql://u:p@host.example/db?sslmode=require&channel_binding=require",
     "postgresql+psycopg://u:p@host.example/db?sslmode=require&channel_binding=require"),
    ("postgres://u:p@host.example:5432/db", "postgresql+psycopg://u:p@host.example:5432/db"),
    ("postgresql+psycopg://u:p@127.0.0.1:5432/db", "postgresql+psycopg://u:p@127.0.0.1:5432/db"),
    ("sqlite://", "sqlite://"),
])
def test_normalize_url(given, expected):
    assert normalize_url(given) == expected


def test_make_engine_uses_psycopg_for_plain_postgres_url():
    engine = make_engine("postgresql://u:p@host.example/db?sslmode=require")
    assert engine.dialect.driver == "psycopg"
    assert engine.url.query["sslmode"] == "require"


def _flaky_create_all(monkeypatch, failures):
    calls = []
    real = Base.metadata.create_all

    def create_all(engine):
        calls.append(engine)
        if len(calls) <= failures:
            raise OperationalError("connect", {}, Exception("server is waking up"))
        real(engine)

    monkeypatch.setattr(Base.metadata, "create_all", create_all)
    return calls


def test_init_db_retries_until_the_database_answers(monkeypatch):
    calls = _flaky_create_all(monkeypatch, failures=2)
    sleeps = []
    engine = make_engine("sqlite://")
    init_db(engine, attempts=3, delay_s=3, sleep=sleeps.append)
    assert len(calls) == 3
    assert sleeps == [3, 3]
    assert "students" in inspect(engine).get_table_names()


def test_init_db_gives_a_clear_error_without_the_password(monkeypatch):
    calls = _flaky_create_all(monkeypatch, failures=99)
    sleeps = []
    engine = make_engine("postgresql://seatwise:marker-pass-123@db.invalid:5432/seatwise")
    with pytest.raises(RuntimeError, match="after 3 attempts") as excinfo:
        init_db(engine, attempts=3, delay_s=3, sleep=sleeps.append)
    assert len(calls) == 3
    assert len(sleeps) == 2  # no wait after the last try
    assert "marker-pass-123" not in str(excinfo.value)
    assert excinfo.value.__cause__ is None


def test_safe_reason_masks_the_password():
    error = OperationalError("connect", {}, Exception("failed for marker-pass-123\nmore detail"))
    assert db._safe_reason(error, "marker-pass-123") == "failed for ***"


def test_init_db_does_not_wait_when_the_first_try_works(monkeypatch):
    calls = _flaky_create_all(monkeypatch, failures=0)
    sleeps = []
    init_db(make_engine("sqlite://"), sleep=sleeps.append)
    assert len(calls) == 1
    assert sleeps == []
