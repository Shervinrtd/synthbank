"""Floor baseline: every column sampled on its own from its real distribution.

Each column's distribution is perfect, but all relations between columns are lost.
Any real generator must beat it on correlations and on the utility test.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from synthbank.features.dataset import Metadata
from synthbank.models.base import Synthesizer


class IndependentColumns(Synthesizer):
    name = "independent"

    def fit(self, df: pd.DataFrame, metadata: Metadata) -> IndependentColumns:
        self.columns_ = {c: df[c].to_numpy() for c in df.columns}
        return self

    def sample(self, n: int) -> pd.DataFrame:
        rng = np.random.default_rng(self.seed)
        return pd.DataFrame(
            {c: rng.choice(v, size=n, replace=True) for c, v in self.columns_.items()}
        )
