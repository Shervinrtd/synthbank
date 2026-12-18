"""Privacy: does the synthetic table copy or reveal real training customers?

These are empirical attack tests, not a formal guarantee such as differential privacy.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score
from sklearn.neighbors import NearestNeighbors

from synthbank.evaluation.encode import encode, make_encoder
from synthbank.features.dataset import Metadata


def _nearest(reference: np.ndarray, query: np.ndarray) -> np.ndarray:
    nn = NearestNeighbors(n_neighbors=1).fit(reference)
    return nn.kneighbors(query)[0][:, 0]


def dcr_ratio(train: pd.DataFrame, test: pd.DataFrame, syn: pd.DataFrame, metadata: Metadata):
    """Distance to closest record.

    Median distance from synthetic rows to their nearest training row, divided by the
    same median for real held-out rows. Around 1 or above: synthetic rows are no closer
    to training customers than new real customers are. Well below 1: memorisation.
    """
    enc = make_encoder(metadata).fit(train)
    tr, te, sy = encode(enc, train), encode(enc, test), encode(enc, syn)
    syn_d, test_d = _nearest(tr, sy), _nearest(tr, te)
    return float(np.median(syn_d) / np.median(test_d)), syn_d


def exact_copy_rate(train: pd.DataFrame, syn: pd.DataFrame) -> float:
    """Share of synthetic rows identical (after rounding) to a training row."""

    def keys(df):
        return set(map(tuple, df.round(2).astype(str).to_numpy()))

    train_keys = keys(train)
    return float(np.mean([tuple(r) in train_keys for r in syn.round(2).astype(str).to_numpy()]))


def membership_inference_auc(
    train: pd.DataFrame, test: pd.DataFrame, syn: pd.DataFrame, metadata: Metadata, seed: int = 0
) -> float:
    """Distance-based membership attack. The attacker sees only the synthetic table and
    guesses that real rows lying close to a synthetic row were in the training set.
    Members: training rows; non-members: held-out rows (equal numbers).
    AUC 0.5 = the attack does no better than a coin flip."""
    members = train.sample(len(test), random_state=seed)
    enc = make_encoder(metadata).fit(train)
    sy = encode(enc, syn)
    d_members = _nearest(sy, encode(enc, members))
    d_non = _nearest(sy, encode(enc, test))
    y = np.r_[np.ones(len(d_members)), np.zeros(len(d_non))]
    return float(roc_auc_score(y, -np.r_[d_members, d_non]))
