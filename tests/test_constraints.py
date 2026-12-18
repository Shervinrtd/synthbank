"""The schema rejects rows that break keys or business rules."""

import psycopg
import pytest

errors = psycopg.errors

LOAN = (
    "INSERT INTO core.loan (loan_id, account_id, granted_date, amount, duration, payments, status) "
    "VALUES (%s, %s, '1994-01-01', %s, %s, 1000, %s)"
)


def test_loan_with_missing_account_is_rejected(loaded_db):
    with pytest.raises(errors.ForeignKeyViolation):
        loaded_db.execute(LOAN, (9001, 999_999, 12000, 12, "A"))


@pytest.mark.parametrize(
    ("amount", "duration", "status"),
    [
        (12000, 12, "E"),  # status outside A-D
        (0, 12, "A"),  # amount must be positive
        (12000, 18, "A"),
    ],  # duration not a multiple of 12 up to 60
)
def test_loan_check_constraints(empty_db, amount, duration, status):
    empty_db.execute(
        "INSERT INTO core.district VALUES (1,'d','r',1,0,0,0,0,0,50,1,NULL,1,1,NULL,1)"
    )
    empty_db.execute("INSERT INTO core.account VALUES (1, 1, 'monthly', '1993-01-01')")
    with pytest.raises(errors.CheckViolation):
        empty_db.execute(LOAN, (1, 1, amount, duration, status))


def test_one_loan_per_account(loaded_db):
    with pytest.raises(errors.UniqueViolation):
        loaded_db.execute(LOAN, (9002, 1, 12000, 12, "C"))


def test_one_owner_per_account(loaded_db):
    with pytest.raises(errors.UniqueViolation):
        loaded_db.execute("INSERT INTO core.disp VALUES (99, 3, 1, 'OWNER')")


def test_client_with_missing_district_is_rejected(loaded_db):
    with pytest.raises(errors.ForeignKeyViolation):
        loaded_db.execute("INSERT INTO core.client VALUES (99, '700101', '1970-01-01', 'M', 12345)")


def test_cannot_delete_account_that_has_transactions(loaded_db):
    with pytest.raises(errors.ForeignKeyViolation):
        loaded_db.execute("DELETE FROM core.account WHERE account_id = 1")
