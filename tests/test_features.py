"""core.account_features: one row per account, no data from after the reference date."""

import datetime as dt


def features(conn, account_id):
    cur = conn.execute("SELECT * FROM core.account_features WHERE account_id = %s", (account_id,))
    names = [c.name for c in cur.description]
    return dict(zip(names, cur.fetchone(), strict=True))


def test_one_row_per_account(loaded_db):
    n_rows, n_accounts = loaded_db.execute(
        "SELECT count(*), count(DISTINCT account_id) FROM core.account_features"
    ).fetchone()
    (n_core,) = loaded_db.execute("SELECT count(*) FROM core.account").fetchone()
    assert n_rows == n_accounts == n_core


def test_reference_date_is_loan_date(loaded_db):
    assert features(loaded_db, 1)["reference_date"] == dt.date(1993, 7, 5)


def test_transactions_after_loan_are_excluded(loaded_db):
    # Account 1 has a sanction-interest debit with a negative balance AFTER its loan
    # was granted. Counting it would leak the default label into the features.
    f = features(loaded_db, 1)
    assert f["n_trans"] == 2
    assert f["n_negative_balance"] == 0
    assert f["n_sanction_interest"] == 0
    assert f["balance_last"] == 1600


def test_card_issued_after_loan_is_excluded(loaded_db):
    assert features(loaded_db, 1)["card_type"] == "none"


def test_owner_and_loan_fields(loaded_db):
    f = features(loaded_db, 2)
    assert (f["owner_gender"], f["n_disponents"]) == ("M", 1)
    assert f["owner_age"] == 48  # born 1945-02-04, loan granted 1993-07-11
    assert (f["loan_status"], f["loan_default"]) == ("A", False)
    assert features(loaded_db, 1)["loan_default"] is True
