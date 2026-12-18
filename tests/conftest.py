"""Shared fixtures.

Database tests need the Postgres server at DATABASE_URL (`make db-up` locally, a
service container in CI), but they never touch that database itself: they drop and
recreate the schemas, so they run in a separate `<name>_test` database on the same
server, created on first use. The data you loaded with `make load` is left alone.

Locally the tests are skipped if no server is running; in CI (CI env var set) a
missing server is an error, so a broken service container can never turn the build
green with 0 tests run."""

import os
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from synthbank import db

FIXTURES = Path(__file__).parent / "fixtures"


def test_dsn(url: str) -> str:
    """Same server and user as `url`, database name with a `_test` suffix."""
    name = conninfo_to_dict(url).get("dbname") or "synthbank"
    return make_conninfo(url, dbname=name if name.endswith("_test") else f"{name}_test")


@pytest.fixture(scope="session")
def conninfo() -> str:
    url = db.dsn()
    try:
        with psycopg.connect(url, connect_timeout=3, autocommit=True) as conn:
            test_url = test_dsn(url)
            test_name = conninfo_to_dict(test_url)["dbname"]
            exists = conn.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s", (test_name,)
            ).fetchone()
            if not exists:
                conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(test_name)))
    except psycopg.OperationalError:
        if os.environ.get("CI"):
            pytest.fail(f"no Postgres at {url} (required in CI)")
        pytest.skip(f"no Postgres at {url}")
    assert conninfo_to_dict(test_url)["dbname"].endswith("_test")  # never the real data
    return test_url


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
