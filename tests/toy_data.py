"""A small random table with the modelling columns, for fast model and metric tests."""

import numpy as np
import pandas as pd

from synthbank.features.dataset import COLUMNS, coerce


def toy_loans(n: int = 200, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    duration = rng.choice([12, 24, 36, 48, 60], n)
    payments = rng.integers(500, 9000, n).astype(float)
    balance_mean = rng.normal(40000, 10000, n)
    balance_min = balance_mean - rng.uniform(1000, 45000, n)
    df = pd.DataFrame(
        {
            "statement_frequency": rng.choice(["monthly", "weekly", "after_transaction"], n),
            "account_age_days": rng.integers(100, 1500, n),
            "owner_gender": rng.choice(["F", "M"], n),
            "owner_age": rng.integers(18, 70, n),
            "n_disponents": rng.integers(0, 2, n),
            "card_type": rng.choice(["none", "classic", "gold"], n),
            "district_region": rng.choice(["Prague", "north Moravia", "south Bohemia"], n),
            "district_avg_salary": rng.integers(8000, 12500, n),
            "district_unemployment_96": rng.uniform(0.4, 9, n).round(2),
            "district_urban_ratio": rng.uniform(30, 100, n).round(1),
            "n_trans": rng.integers(10, 300, n),
            "trans_per_month": rng.uniform(2, 10, n).round(2),
            "monthly_inflow_mean": rng.uniform(5000, 60000, n).round(2),
            "monthly_outflow_mean": rng.uniform(5000, 60000, n).round(2),
            "balance_mean": balance_mean.round(2),
            "balance_min": balance_min.round(2),
            "balance_std": rng.uniform(1000, 20000, n).round(2),
            "balance_last": (balance_mean + rng.normal(0, 5000, n)).clip(balance_min).round(2),
            "n_negative_balance": np.where(balance_min < 0, rng.integers(1, 5, n), 0),
            "n_orders": rng.integers(0, 5, n),
            "orders_amount_total": rng.uniform(0, 15000, n).round(2),
            "has_household_order": rng.choice([True, False], n),
            "loan_amount": payments * duration,
            "loan_duration": duration,
            "loan_payments": payments,
            "loan_default": balance_min < -2000,  # learnable target
        }
    )
    return coerce(df[list(COLUMNS)])
