"""End-to-end load of the mini fixture through raw -> core."""

import datetime as dt


def test_row_counts(loaded_db):
    expected = {
        "district": 3,
        "client": 3,
        "account": 2,
        "disp": 3,
        "card": 1,
        "loan": 2,
        "payment_order": 3,
        "trans": 5,
    }
    for table, n in expected.items():
        assert loaded_db.execute(f"SELECT count(*) FROM core.{table}").fetchone()[0] == n, table


def test_missing_district_stats_become_null(loaded_db):
    row = loaded_db.execute(
        "SELECT unemployment_95, crimes_95 FROM core.district WHERE district_id = 69"
    ).fetchone()
    assert row == (None, None)


def test_client_decoded(loaded_db):
    row = loaded_db.execute(
        "SELECT gender, birth_date FROM core.client WHERE client_id = 1"
    ).fetchone()
    assert row == ("F", dt.date(1970, 12, 13))


def test_default_flag(loaded_db):
    rows = loaded_db.execute("SELECT status, is_default FROM core.loan ORDER BY loan_id").fetchall()
    assert rows == [("B", True), ("A", False)]


def test_codes_translated(loaded_db):
    row = loaded_db.execute(
        "SELECT direction, operation, purpose, partner_bank FROM core.trans WHERE trans_id = 207264"
    ).fetchone()
    assert row == ("debit", "remittance_other_bank", "household", "YZ")
    freq = loaded_db.execute("SELECT frequency FROM core.account WHERE account_id = 2").fetchone()
    assert freq == ("weekly",)


def test_tests_use_a_separate_database(conninfo):
    from psycopg.conninfo import conninfo_to_dict

    from synthbank import db

    assert conninfo_to_dict(conninfo)["dbname"].endswith("_test")
    assert conninfo_to_dict(conninfo)["dbname"] != conninfo_to_dict(db.dsn()).get("dbname")
