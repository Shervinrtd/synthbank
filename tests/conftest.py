"""Shared fixtures. Database tests need a Postgres at DATABASE_URL
(`make db-up` locally, a service container in CI). Locally they are skipped if
no database is running; in CI (CI env var set) a missing database is an error,
so a broken service container can never turn the build green with 0 tests run."""

import os
from pathlib import Path

import psycopg
import pytest

from synthbank import db

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def conninfo() -> str:
    url = db.dsn()
    try:
        psycopg.connect(url, connect_timeout=3).close()
    except psycopg.OperationalError:
        if os.environ.get("CI"):
            pytest.fail(f"no Postgres at {url} (required in CI)")
        pytest.skip(f"no Postgres at {url}")
    return url


@pytest.fixture
def empty_db(conninfo):
    """A connection to freshly created raw/core schemas with no data."""
    with psycopg.connect(conninfo, autocommit=True) as conn:
        db.run_sql_file(conn, db.SQL_DIR / "01_schema.sql")
        yield conn


@pytest.fixture
def loaded_db(conninfo):
    """The tiny Berka-format fixture loaded through the real loader."""
    db.load(FIXTURES / "berka_mini", conninfo)
    with psycopg.connect(conninfo, autocommit=True) as conn:
        yield conn
