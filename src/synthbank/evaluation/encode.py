"""Turn a mixed table into numbers: scaled numerics + one-hot categoricals.

Always fitted on the REAL training data, then applied unchanged to synthetic and
test rows, so every table is measured on the same scale.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder, RobustScaler

from synthbank.features.dataset import Metadata


def make_encoder(metadata: Metadata, exclude: tuple[str, ...] = ()) -> ColumnTransformer:
    num = [c for c in metadata.numerical if c not in exclude]
    cat = [c for c in metadata.categorical if c not in exclude]
    return ColumnTransformer(
        [
            ("num", RobustScaler(), num),
            ("cat", OneHotEncoder(handle_unknown="ignore", sparse_output=False), cat),
        ]
    )


def encode(encoder: ColumnTransformer, df: pd.DataFrame) -> np.ndarray:
    return np.asarray(encoder.transform(df), dtype=float)
