"""Bootstrap confidence intervals on the real test set."""

from __future__ import annotations

from collections.abc import Callable

import numpy as np

Metric = Callable[[np.ndarray, np.ndarray], float]


def bootstrap_indices(n: int, n_boot: int = 1000, seed: int = 0) -> np.ndarray:
    """Resamples of the test rows, shared by every model so comparisons are paired."""
    rng = np.random.default_rng(seed)
    return rng.integers(0, n, size=(n_boot, n))


def bootstrap_metric(
    y: np.ndarray, probas: list[np.ndarray], metric: Metric, idx: np.ndarray
) -> np.ndarray:
    """Metric on each resample, averaged over the seeds' predictions (one per seed).
    Resamples with a single class are skipped (NaN), since AUC is undefined there."""
    out = np.full(len(idx), np.nan)
    for b, rows in enumerate(idx):
        yb = y[rows]
        if yb.min() == yb.max():
            continue
        out[b] = np.mean([metric(yb, p[rows]) for p in probas])
    return out


def ci95(values: np.ndarray) -> tuple[float, float]:
    v = values[~np.isnan(values)]
    return float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))
