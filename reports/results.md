Train 545 / test 137 real loan accounts (15 test defaults); seeds [0, 1, 2]; 1000 bootstrap resamples; TSTR classifier: logreg.

| Model | Mean KS ↓ | Mean TVD ↓ | Assoc. diff ↓ | Rule violations ↓ | Detection AUC (→0.5) | TSTR ROC-AUC ↑ (95% CI) | vs real (95% CI) | DCR ratio ↑ | Exact copies | MIA AUC (→0.5) | Fit time |
|---|---|---|---|---|---|---|---|---|---|---|---|
| independent | 0.032 (0.028–0.037) | 0.027 | 0.113 | 99.6% | 0.997 | 0.532 (0.449–0.617) | -0.297 (-0.436–-0.143) | 1.31 | 0.0% | 0.449 | 0.0 s |
| gaussian_copula | 0.064 (0.063–0.065) | 0.029 | 0.050 | 99.1% | 0.988 | 0.747 (0.620–0.852) | -0.082 (-0.173–+0.021) | 1.19 | 0.0% | 0.461 | 2.1 s |
| real data (held-out vs train) | 0.058 | 0.050 | 0.068 | 0.0% | 0.474 | 0.829 (0.708–0.934) | — | — | — | — | — |

## Utility detail (train on synthetic, test on real)

| Model | Classifier | ROC-AUC (95% CI) | per seed | PR-AUC | F1 (default) |
|---|---|---|---|---|---|
| independent | logreg | 0.532 (0.449–0.617) | 0.522, 0.616, 0.466 | 0.141 | 0.201 |
| independent | boosting | 0.527 (0.444–0.610) | 0.595, 0.466, 0.523 | 0.219 | 0.104 |
| gaussian_copula | logreg | 0.747 (0.620–0.852) | 0.708, 0.804, 0.733 | 0.395 | 0.318 |
| gaussian_copula | boosting | 0.583 (0.474–0.682) | 0.539, 0.672, 0.532 | 0.167 | 0.067 |
| real data | logreg | 0.829 (0.708–0.934) | | 0.506 | 0.450 |
| real data | boosting | 0.893 (0.794–0.970) | | 0.672 | 0.522 |

## Share of synthetic rows breaking each business rule

| Rule | independent | gaussian_copula |
|---|---|---|
| amount_ne_payments_x_duration | 99.6% | 99.0% |
| duration_not_allowed | 0.0% | 0.0% |
| non_positive_loan | 0.0% | 0.0% |
| min_balance_above_mean | 0.1% | 0.0% |
| min_balance_above_last | 0.4% | 0.6% |
| negative_balance_mismatch | 7.3% | 17.4% |
| negative_count | 0.0% | 0.0% |
