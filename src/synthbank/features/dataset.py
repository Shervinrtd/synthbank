"""The modelling table: one row per loan account, from core.account_features.

Generators learn this table; the loan-default classifier in the utility test is
trained on it. The 20% test split is never shown to a generator.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
import psycopg
from sklearn.model_selection import train_test_split

from synthbank import db

TARGET = "loan_default"

# Column -> kind. "categorical" columns are strings or booleans; the rest are numbers.
COLUMNS: dict[str, str] = {
    "statement_frequency": "categorical",
    "account_age_days": "numerical",
    "owner_gender": "categorical",
    "owner_age": "numerical",
    "n_disponents": "numerical",
    "card_type": "categorical",
    "district_region": "categorical",
    "district_avg_salary": "numerical",
    "district_unemployment_96": "numerical",
    "district_urban_ratio": "numerical",
    "n_trans": "numerical",
    "trans_per_month": "numerical",
    "monthly_inflow_mean": "numerical",
    "monthly_outflow_mean": "numerical",
    "balance_mean": "numerical",
    "balance_min": "numerical",
    "balance_std": "numerical",
    "balance_last": "numerical",
    "n_negative_balance": "numerical",
    "n_orders": "numerical",
    "orders_amount_total": "numerical",
    "has_household_order": "categorical",
    "loan_amount": "numerical",
    "loan_duration": "categorical",  # only 12, 24, 36, 48 or 60 months
    "loan_payments": "numerical",
    TARGET: "categorical",
}

INTEGER_COLUMNS = {
    "account_age_days",
    "owner_age",
    "n_disponents",
    "n_trans",
    "n_negative_balance",
    "n_orders",
    "loan_amount",
}


@dataclass(frozen=True)
class Metadata:
    columns: dict[str, str]

    @property
    def numerical(self) -> list[str]:
        return [c for c, k in self.columns.items() if k == "numerical"]

    @property
    def categorical(self) -> list[str]:
        return [c for c, k in self.columns.items() if k == "categorical"]


METADATA = Metadata(COLUMNS)


def coerce(df: pd.DataFrame) -> pd.DataFrame:
    """Fix dtypes so real and synthetic tables compare like for like."""
    out = df[list(COLUMNS)].copy()
    for col in METADATA.numerical:
        out[col] = pd.to_numeric(out[col]).astype(float)
    for col in METADATA.categorical:
        out[col] = out[col].astype(str)
    return out


def load_loans(conninfo: str | None = None) -> pd.DataFrame:
    sql = (
        f"SELECT {', '.join(COLUMNS)} FROM core.account_features WHERE has_loan ORDER BY account_id"
    )
    with psycopg.connect(conninfo or db.dsn()) as conn, conn.cursor() as cur:
        cur.execute(sql)
        df = pd.DataFrame(cur.fetchall(), columns=[c.name for c in cur.description])
    return coerce(df)


def split(df: pd.DataFrame, seed: int = 0, test_size: float = 0.2):
    """Stratified on the target so both halves keep the ~11% default rate."""
    train, test = train_test_split(df, test_size=test_size, stratify=df[TARGET], random_state=seed)
    return train.reset_index(drop=True), test.reset_index(drop=True)
