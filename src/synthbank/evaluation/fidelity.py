"""Fidelity: does the synthetic table look like the real one?"""

from __future__ import annotations

import itertools

import numpy as np
import pandas as pd
from scipy.stats import chi2_contingency, ks_2samp
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict

from synthbank.evaluation.encode import encode, make_encoder
from synthbank.features.dataset import Metadata


def ks_statistics(real: pd.DataFrame, syn: pd.DataFrame, columns: list[str]) -> dict[str, float]:
    """Kolmogorov-Smirnov statistic per numeric column (0 = identical distributions)."""
    return {c: float(ks_2samp(real[c], syn[c]).statistic) for c in columns}


def tv_distances(real: pd.DataFrame, syn: pd.DataFrame, columns: list[str]) -> dict[str, float]:
    """Total variation distance per categorical column (0 = identical frequencies)."""
    out = {}
    for c in columns:
        p = real[c].value_counts(normalize=True)
        q = syn[c].value_counts(normalize=True)
        p, q = p.align(q, fill_value=0.0)
        out[c] = float(0.5 * np.abs(p - q).sum())
    return out


def cramers_v(x: pd.Series, y: pd.Series) -> float:
    table = pd.crosstab(x, y)
    if min(table.shape) < 2:
        return 0.0
    chi2 = chi2_contingency(table, correction=False)[0]
    n = table.to_numpy().sum()
    return float(np.sqrt(chi2 / (n * (min(table.shape) - 1))))


def correlation_ratio(categories: pd.Series, values: pd.Series) -> float:
    """Eta: how much of a numeric column's variance a categorical column explains."""
    total = ((values - values.mean()) ** 2).sum()
    if total == 0:
        return 0.0
    between = sum(len(g) * (g.mean() - values.mean()) ** 2 for _, g in values.groupby(categories))
    return float(np.sqrt(between / total))


def association(df: pd.DataFrame, a: str, b: str, metadata: Metadata) -> float:
    kinds = (metadata.columns[a], metadata.columns[b])
    if kinds == ("numerical", "numerical"):
        r = df[a].corr(df[b])
        return 0.0 if np.isnan(r) else float(r)
    if kinds == ("categorical", "categorical"):
        return cramers_v(df[a], df[b])
    cat, num = (a, b) if kinds[0] == "categorical" else (b, a)
    return correlation_ratio(df[cat], df[num])


def association_difference(real: pd.DataFrame, syn: pd.DataFrame, metadata: Metadata) -> float:
    """Mean absolute difference between the real and synthetic association matrices,
    over all column pairs (Pearson, Cramer's V or correlation ratio by column types)."""
    diffs = [
        abs(association(real, a, b, metadata) - association(syn, a, b, metadata))
        for a, b in itertools.combinations(metadata.columns, 2)
    ]
    return float(np.mean(diffs))


def detection_auc(
    real: pd.DataFrame, syn: pd.DataFrame, metadata: Metadata, seed: int = 0
) -> float:
    """ROC-AUC of a classifier telling real rows from synthetic ones (5-fold CV).
    0.5 = indistinguishable; 1.0 = trivially told apart."""
    n = min(len(real), len(syn))
    both = pd.concat([real.sample(n, random_state=seed), syn.sample(n, random_state=seed)])
    y = np.r_[np.zeros(n), np.ones(n)]
    x = encode(make_encoder(metadata).fit(both), both)
    clf = HistGradientBoostingClassifier(max_iter=200, random_state=seed)
    cv = StratifiedKFold(5, shuffle=True, random_state=seed)
    proba = cross_val_predict(clf, x, y, cv=cv, method="predict_proba")[:, 1]
    return float(roc_auc_score(y, proba))
