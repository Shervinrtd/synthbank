"""Evaluation metrics on tiny inputs with known answers."""

import numpy as np
import pandas as pd
import pytest

from synthbank.evaluation import fidelity, privacy, rules, stats, utility
from synthbank.features.dataset import METADATA
from tests.toy_data import toy_loans


@pytest.fixture(scope="module")
def real():
    return toy_loans(200, seed=0)


def test_ks_zero_for_identical_and_one_for_disjoint():
    a = pd.DataFrame({"x": [1.0, 2.0, 3.0]})
    assert fidelity.ks_statistics(a, a, ["x"])["x"] == 0
    assert fidelity.ks_statistics(a, a + 10, ["x"])["x"] == 1


def test_tvd_known_value():
    a = pd.DataFrame({"c": ["x", "x", "y", "y"]})
    b = pd.DataFrame({"c": ["x", "x", "x", "z"]})
    # p = (x .5, y .5, z 0), q = (x .75, y 0, z .25) -> 0.5 * (.25 + .5 + .25)
    assert fidelity.tv_distances(a, b, ["c"])["c"] == pytest.approx(0.5)


def test_cramers_v_and_correlation_ratio_extremes():
    x = pd.Series(list("aabb") * 10)
    assert fidelity.cramers_v(x, x) == pytest.approx(1.0)
    assert fidelity.correlation_ratio(x, x.map({"a": 1.0, "b": 5.0})) == pytest.approx(1.0)
    assert fidelity.correlation_ratio(x, pd.Series([3.0] * 40)) == 0.0


def test_association_difference_zero_on_same_table(real):
    assert fidelity.association_difference(real, real, METADATA) == pytest.approx(0.0)


def test_detection_auc_high_for_obviously_fake(real):
    fake = real.copy()
    fake["loan_amount"] = -fake["loan_amount"]
    assert fidelity.detection_auc(real, fake, METADATA) > 0.95


def test_rules_pass_on_valid_rows_and_catch_broken_ones(real):
    assert rules.violation_rate(real) == 0.0
    broken = real.head(4).copy()
    broken.loc[0, "loan_amount"] *= 1.05  # amount != payments x duration (beyond 1%)
    broken.loc[1, "loan_duration"] = "18"
    broken.loc[2, "balance_min"] = broken.loc[2, "balance_mean"] + 1
    checks = rules.rule_checks(broken)
    assert checks.loc[0, "amount_ne_payments_x_duration"]
    assert checks.loc[1, "duration_not_allowed"]
    assert checks.loc[2, "min_balance_above_mean"]
    assert rules.violation_rate(broken) == pytest.approx(0.75)


def test_scores_perfect_and_single_class():
    y = np.array([0, 0, 1, 1])
    assert utility.scores(y, np.array([0.1, 0.2, 0.8, 0.9]))["roc_auc"] == 1.0
    assert np.isnan(utility.scores(y, None)["roc_auc"])


def test_tstr_learns_the_toy_target(real):
    test = toy_loans(150, seed=1)
    p = utility.predict_default(real, test, METADATA, "logreg")
    assert utility.scores(utility.labels(test), p)["roc_auc"] > 0.9


def test_bootstrap_ci_contains_point_estimate():
    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, 300)
    p = y * 0.3 + rng.uniform(0, 1, 300)  # informative but noisy
    idx = stats.bootstrap_indices(len(y), 300, seed=0)
    from sklearn.metrics import roc_auc_score

    boot = stats.bootstrap_metric(y, [p], roc_auc_score, idx)
    lo, hi = stats.ci95(boot)
    assert lo < roc_auc_score(y, p) < hi


def test_copying_the_training_data_is_flagged(real):
    test = toy_loans(100, seed=1)
    ratio, _ = privacy.dcr_ratio(real, test, real.copy(), METADATA)
    assert ratio == 0.0
    assert privacy.exact_copy_rate(real, real) == 1.0
    assert privacy.membership_inference_auc(real, test, real.copy(), METADATA) > 0.95


def test_fresh_data_does_not_look_like_a_leak(real):
    test, fresh = toy_loans(100, seed=1), toy_loans(200, seed=2)
    ratio, _ = privacy.dcr_ratio(real, test, fresh, METADATA)
    assert 0.8 < ratio < 1.25
    assert privacy.exact_copy_rate(real, fresh) == 0.0
    assert 0.35 < privacy.membership_inference_auc(real, test, fresh, METADATA) < 0.65
