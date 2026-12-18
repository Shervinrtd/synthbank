"""Utility: train a loan-default classifier on synthetic data, test it on real data
(TSTR), and compare with training on real data (TRTR).

Default is rare (~11%), so accuracy is not reported: ROC-AUC, precision-recall AUC
and F1 of the default class are.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score
from sklearn.pipeline import make_pipeline

from synthbank.evaluation.encode import make_encoder
from synthbank.features.dataset import TARGET, Metadata

CLASSIFIERS = ("logreg", "boosting")


def make_classifier(kind: str, metadata: Metadata, seed: int):
    encoder = make_encoder(metadata, exclude=(TARGET,))
    if kind == "logreg":
        model = LogisticRegression(max_iter=2000, class_weight="balanced", alpha=2.0)
    elif kind == "boosting":
        model = HistGradientBoostingClassifier(
            max_iter=200, learning_rate=0.05, class_weight="balanced", random_state=seed
        )
    else:
        raise ValueError(kind)
    return make_pipeline(encoder, model)


def labels(df: pd.DataFrame) -> np.ndarray:
    return (df[TARGET].astype(str) == "True").to_numpy().astype(int)


def predict_default(
    train: pd.DataFrame, test: pd.DataFrame, metadata: Metadata, kind: str, seed: int = 0
) -> np.ndarray | None:
    """Probability of default for each test row, or None if the training table
    has only one class (a generator that never produces a default)."""
    y = labels(train)
    if y.min() == y.max():
        return None
    clf = make_classifier(kind, metadata, seed).fit(train.drop(columns=TARGET), y)
    return clf.predict_proba(test.drop(columns=TARGET))[:, 1]


def scores(y_true: np.ndarray, proba: np.ndarray) -> dict[str, float]:
    if proba is None or y_true.min() == y_true.max():
        return {"roc_auc": np.nan, "pr_auc": np.nan, "f1": np.nan}
    return {
        "roc_auc": float(roc_auc_score(y_true, proba)),
        "pr_auc": float(average_precision_score(y_true, proba)),
        "f1": float(f1_score(y_true, proba >= 0.5, zero_division=0)),
    }
