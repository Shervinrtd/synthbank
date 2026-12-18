"""The SQL decode helpers: dates, gender from birth number, Czech codes."""

import datetime as dt

import psycopg
import pytest


@pytest.mark.parametrize(
    ("birth_number", "gender", "birth_date"),
    [
        ("706213", "F", dt.date(1970, 12, 13)),  # month 62 -> December, female
        ("450204", "M", dt.date(1945, 2, 4)),
        ("406009", "F", dt.date(1940, 10, 9)),
        ("51010", "M", dt.date(1905, 10, 10)),  # leading zero lost in an integer column
    ],
)
def test_birth_number_decoding(empty_db, birth_number, gender, birth_date):
    row = empty_db.execute(
        "SELECT core.birth_number_gender(%s), core.birth_number_date(%s)",
        (birth_number, birth_number),
    ).fetchone()
    assert row == (gender, birth_date)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("930101", dt.date(1993, 1, 1)), ("981016 00:00:00", dt.date(1998, 10, 16))],
)
def test_yymmdd_to_date(empty_db, raw, expected):
    assert empty_db.execute("SELECT core.yymmdd_to_date(%s)", (raw,)).fetchone()[0] == expected


def test_known_code_is_translated(empty_db):
    sql = "SELECT core.map_code('trans.type', 'PRIJEM')"
    assert empty_db.execute(sql).fetchone()[0] == "credit"


def test_blank_code_maps_to_null(empty_db):
    assert empty_db.execute("SELECT core.map_code('trans.k_symbol', ' ')").fetchone()[0] is None


def test_unknown_code_fails_loudly(empty_db):
    with pytest.raises(psycopg.errors.RaiseException, match="Unknown code"):
        empty_db.execute("SELECT core.map_code('trans.type', 'NEZNAMY')")
