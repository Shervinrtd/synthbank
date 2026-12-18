"""Score every generator on fidelity, utility and privacy, and print the results table.

    python -m synthbank.evaluation.run                       # both baselines, seeds 0 1 2
    python -m synthbank.evaluation.run --models gaussian_copula --seeds 0

Protocol (docs: README "Evaluation"):
  - real loan accounts split 80/20, stratified on default; generators see only the 80%;
  - each model is trained with 3 seeds; each fit samples as many rows as the training set;
  - utility CIs: 1,000 bootstrap resamples of the real test set, shared by all models,
    with the metric averaged over the 3 seeds inside each resample;
  - "vs real" is the paired difference to training on real data over the same resamples.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from synthbank.evaluation import fidelity, privacy, rules, stats, utility
from synthbank.features.dataset import METADATA, load_loans, split
from synthbank.models import MODELS

log = logging.getLogger(__name__)
HEADLINE_CLASSIFIER = "logreg"  # fixed before looking at results; boosting is reported too
REPORTS = Path("reports")


def fidelity_scores(real: pd.DataFrame, syn: pd.DataFrame, seed: int) -> dict:
    ks = fidelity.ks_statistics(real, syn, METADATA.numerical)
    tvd = fidelity.tv_distances(real, syn, METADATA.categorical)
    per_column = {**ks, **tvd}
    worst = sorted(per_column, key=per_column.get, reverse=True)[:3]
    return {
        "mean_ks": float(np.mean(list(ks.values()))),
        "mean_tvd": float(np.mean(list(tvd.values()))),
        "worst_columns": {c: round(per_column[c], 3) for c in worst},
        "assoc_diff": fidelity.association_difference(real, syn, METADATA),
        "rule_violations": rules.violation_rate(syn),
        "rule_breakdown": rules.rule_checks(syn).mean().round(4).to_dict(),
        "detection_auc": fidelity.detection_auc(real, syn, METADATA, seed),
    }


def evaluate(models: list[str], seeds: list[int], n_boot: int = 1000, conninfo=None) -> dict:
    data = load_loans(conninfo)
    train, test = split(data, seed=0)
    y_test = utility.labels(test)
    idx = stats.bootstrap_indices(len(test), n_boot, seed=0)
    log.info("train %d rows, test %d rows (%d defaults)", len(train), len(test), y_test.sum())

    results: dict = {
        "n_train": len(train),
        "n_test": len(test),
        "n_test_defaults": int(y_test.sum()),
        "models": {},
    }

    # Ceiling: train on real, test on real. Seeds only matter for boosting.
    real_probas = {
        k: [utility.predict_default(train, test, METADATA, k, s) for s in seeds]
        for k in utility.CLASSIFIERS
    }
    real_boot = {
        k: stats.bootstrap_metric(y_test, p, roc_auc_score, idx) for k, p in real_probas.items()
    }
    results["real"] = {
        k: {
            "roc_auc": float(np.nanmean(v)),
            "roc_auc_ci95": stats.ci95(v),
            **{
                m: float(np.mean([utility.scores(y_test, p)[m] for p in real_probas[k]]))
                for m in ("pr_auc", "f1")
            },
        }
        for k, v in real_boot.items()
    }
    # Reference: how different are two REAL samples (train vs held-out)? This is the
    # noise floor for the fidelity metrics at this sample size.
    results["real_holdout_fidelity"] = fidelity_scores(train, test, seed=0)

    for name in models:
        per_seed, probas = [], {k: [] for k in utility.CLASSIFIERS}
        for seed in seeds:
            t0 = time.perf_counter()
            model = MODELS[name](seed=seed).fit(train, METADATA)
            fit_s = time.perf_counter() - t0
            syn = model.sample(len(train))
            dcr, _ = privacy.dcr_ratio(train, test, syn, METADATA)
            row = {
                "seed": seed,
                "fit_seconds": fit_s,
                **fidelity_scores(train, syn, seed),
                "dcr_ratio": dcr,
                "exact_copies": privacy.exact_copy_rate(train, syn),
                "mia_auc": privacy.membership_inference_auc(train, test, syn, METADATA, seed),
                "syn_default_rate": float(utility.labels(syn).mean()),
            }
            for k in utility.CLASSIFIERS:
                p = utility.predict_default(syn, test, METADATA, k, seed)
                probas[k].append(p)
                row[f"tstr_{k}"] = utility.scores(y_test, p)
            per_seed.append(row)
            log.info("%s seed %d done in %.1fs", name, seed, time.perf_counter() - t0)

        summary = {}
        for k in utility.CLASSIFIERS:
            valid = [p for p in probas[k] if p is not None]
            boot = stats.bootstrap_metric(y_test, valid, roc_auc_score, idx) if valid else None
            if boot is None:
                summary[k] = {"roc_auc": np.nan}
                continue
            diff = boot - real_boot[k]
            summary[k] = {
                "roc_auc": float(np.nanmean(boot)),
                "roc_auc_ci95": stats.ci95(boot),
                "diff_vs_real": float(np.nanmean(diff)),
                "diff_vs_real_ci95": stats.ci95(diff),
                "pr_auc": float(np.nanmean([r[f"tstr_{k}"]["pr_auc"] for r in per_seed])),
                "f1": float(np.nanmean([r[f"tstr_{k}"]["f1"] for r in per_seed])),
                "seed_roc_auc": [r[f"tstr_{k}"]["roc_auc"] for r in per_seed],
            }
        results["models"][name] = {"per_seed": per_seed, "tstr": summary}
    return results


def _mean(rows, key):
    return float(np.mean([r[key] for r in rows]))


def _range(rows, key, fmt):
    vals = [r[key] for r in rows]
    return f"{fmt.format(np.mean(vals))} ({fmt.format(min(vals))}–{fmt.format(max(vals))})"


def results_table(res: dict) -> str:
    k = HEADLINE_CLASSIFIER
    head = (
        "| Model | Mean KS ↓ | Mean TVD ↓ | Assoc. diff ↓ | Rule violations ↓ | "
        "Detection AUC (→0.5) | TSTR ROC-AUC ↑ (95% CI) | vs real (95% CI) | "
        "DCR ratio ↑ | Exact copies | MIA AUC (→0.5) | Fit time |"
    )
    lines = [head, "|" + "---|" * 12]
    for name, m in res["models"].items():
        r, t = m["per_seed"], m["tstr"][k]
        lo, hi = t["roc_auc_ci95"]
        dlo, dhi = t["diff_vs_real_ci95"]
        lines.append(
            f"| {name} | {_range(r, 'mean_ks', '{:.3f}')} | {_mean(r, 'mean_tvd'):.3f} | "
            f"{_mean(r, 'assoc_diff'):.3f} | {100 * _mean(r, 'rule_violations'):.1f}% | "
            f"{_mean(r, 'detection_auc'):.3f} | {t['roc_auc']:.3f} ({lo:.3f}–{hi:.3f}) | "
            f"{t['diff_vs_real']:+.3f} ({dlo:+.3f}–{dhi:+.3f}) | {_mean(r, 'dcr_ratio'):.2f} | "
            f"{100 * _mean(r, 'exact_copies'):.1f}% | {_mean(r, 'mia_auc'):.3f} | "
            f"{_mean(r, 'fit_seconds'):.1f} s |"
        )
    h = res["real_holdout_fidelity"]
    real = res["real"][k]
    lo, hi = real["roc_auc_ci95"]
    lines.append(
        f"| real data (held-out vs train) | {h['mean_ks']:.3f} | {h['mean_tvd']:.3f} | "
        f"{h['assoc_diff']:.3f} | {100 * h['rule_violations']:.1f}% | {h['detection_auc']:.3f} | "
        f"{real['roc_auc']:.3f} ({lo:.3f}–{hi:.3f}) | — | — | — | — | — |"
    )
    return "\n".join(lines)


def rules_table(res: dict) -> str:
    names = list(res["real_holdout_fidelity"]["rule_breakdown"])
    lines = ["| Rule | " + " | ".join(res["models"]) + " |", "|---|" + "---|" * len(res["models"])]
    for rule in names:
        cells = [
            f"{100 * np.mean([r['rule_breakdown'][rule] for r in m['per_seed']]):.1f}%"
            for m in res["models"].values()
        ]
        lines.append(f"| {rule} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def tstr_detail(res: dict) -> str:
    lines = [
        "| Model | Classifier | ROC-AUC (95% CI) | per seed | PR-AUC | F1 (default) |",
        "|---|---|---|---|---|---|",
    ]
    for name, m in res["models"].items():
        for k, t in m["tstr"].items():
            if np.isnan(t["roc_auc"]):
                lines.append(f"| {name} | {k} | n/a (no defaults sampled) | | | |")
                continue
            lo, hi = t["roc_auc_ci95"]
            seeds = ", ".join(f"{v:.3f}" for v in t["seed_roc_auc"])
            lines.append(
                f"| {name} | {k} | {t['roc_auc']:.3f} ({lo:.3f}–{hi:.3f}) | {seeds} | "
                f"{t['pr_auc']:.3f} | {t['f1']:.3f} |"
            )
    for k, t in res["real"].items():
        lo, hi = t["roc_auc_ci95"]
        lines.append(
            f"| real data | {k} | {t['roc_auc']:.3f} ({lo:.3f}–{hi:.3f}) | | "
            f"{t['pr_auc']:.3f} | {t['f1']:.3f} |"
        )
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--models", nargs="+", default=list(MODELS))
    parser.add_argument("--seeds", nargs="+", type=int, default=[0, 1, 2])
    parser.add_argument("--n-boot", type=int, default=1000)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    # A Windows console or pipe may use cp1252, which has no arrows: never crash on print.
    sys.stdout.reconfigure(errors="replace")

    res = evaluate(args.models, args.seeds, args.n_boot)
    table = results_table(res)
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "results.json").write_text(
        json.dumps(res, indent=2, default=float), encoding="utf-8"
    )
    (REPORTS / "results.md").write_text(
        f"Train {res['n_train']} / test {res['n_test']} real loan accounts "
        f"({res['n_test_defaults']} test defaults); seeds {args.seeds}; "
        f"{args.n_boot} bootstrap resamples; TSTR classifier: {HEADLINE_CLASSIFIER}.\n\n"
        + table
        + "\n\n## Utility detail (train on synthetic, test on real)\n\n"
        + tstr_detail(res)
        + "\n\n## Share of synthetic rows breaking each business rule\n\n"
        + rules_table(res)
        + "\n",
        encoding="utf-8",  # the table uses arrows; Windows defaults to cp1252
    )
    print(table)


if __name__ == "__main__":
    main()
