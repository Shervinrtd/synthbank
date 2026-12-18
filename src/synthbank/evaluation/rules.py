"""Business rules a real loan account always satisfies (from the schema and the SQL
exploration). The share of synthetic rows breaking any rule measures how many
impossible records a generator invents."""

from __future__ import annotations

import pandas as pd

VALID_DURATIONS = {"12", "24", "36", "48", "60"}


def rule_checks(df: pd.DataFrame) -> pd.DataFrame:
    """One boolean column per rule; True means the row BREAKS the rule."""
    duration = pd.to_numeric(df["loan_duration"], errors="coerce")
    expected = df["loan_payments"] * duration
    return pd.DataFrame(
        {
            # Schema CHECK: amount = monthly instalment x months (1% tolerance for rounding)
            "amount_ne_payments_x_duration": (df["loan_amount"] - expected).abs()
            > 0.01 * df["loan_amount"].abs(),
            "duration_not_allowed": ~df["loan_duration"].isin(VALID_DURATIONS),
            "non_positive_loan": (df["loan_amount"] <= 0) | (df["loan_payments"] <= 0),
            "min_balance_above_mean": df["balance_min"] > df["balance_mean"] + 0.01,
            "min_balance_above_last": df["balance_min"] > df["balance_last"] + 0.01,
            # A negative minimum balance and a count of negative balances must agree.
            "negative_balance_mismatch": (df["balance_min"] < 0) != (df["n_negative_balance"] > 0),
            "negative_count": (
                df[
                    [
                        "n_trans",
                        "n_orders",
                        "n_disponents",
                        "n_negative_balance",
                        "account_age_days",
                    ]
                ]
                < 0
            ).any(axis=1),
        }
    )


def violation_rate(df: pd.DataFrame) -> float:
    """Share of rows that break at least one rule."""
    return float(rule_checks(df).any(axis=1).mean())
