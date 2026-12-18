# SynthBank

Privacy-safe synthetic banking data on AWS. Banks keep customer data in relational
databases but GDPR stops them handing it to developers or analysts. SynthBank ingests a
relational bank database, catalogs and quality-checks it, trains generative models that
produce synthetic tables, and measures whether that data is useful and leaks no real
customers.

> **Status: v1 (phases 0–3: database, ingestion, baseline models and evaluation) done.** Sections below describe only
> what is built. Results, architecture and cost will be added as each phase is finished
> and measured.

## Dataset

Berka / PKDD'99 Discovery Challenge "financial" dataset: anonymised records of a Czech
bank from the 1990s, 8 linked tables. Source: the
[CTU Prague Relational Learning Repository](https://relational.fel.cvut.cz/dataset/Financial).
The files are not committed; put them in `data/raw/`.

Loaded and validated row counts (every row passes all keys and constraints):

| Table | Rows | Holds |
|---|---:|---|
| district | 77 | demographics per region |
| client | 5,369 | customers |
| account | 4,500 | bank accounts |
| disp | 5,369 | which client may use which account |
| card | 892 | cards issued on a disposition |
| loan | 682 | loans, status A–D (76 defaults, 11.1%) |
| order (`payment_order`) | 6,471 | standing payment orders |
| trans | 1,056,320 | transactions, 1993–1998 |

## Data model

`sql/01_schema.sql` defines two schemas:

- `raw` holds each source file as text, loaded as-is with `COPY`.
- `core` holds typed tables with primary keys, foreign keys, `NOT NULL` and `CHECK`
  constraints, and indexes on every foreign key.

`sql/02_load.sql` casts `raw` into `core`. It converts YYMMDD dates, decodes birth date and
gender from the birth number (month + 50 for women), and translates Czech codes through
the `core.code_map` table. An unknown code stops the load. Loan status B and D are flagged
as `is_default`.

Business rules enforced by the schema include: one owner per account, at most one loan per
account, loan status in A–D, positive amounts, loan duration in {12, 24, 36, 48, 60}, and
loan amount = monthly instalment × duration (found in the data, true for all 682 loans).

`sql/03_views.sql` builds `core.account_features`: one row per account (4,500 rows,
37 columns) with owner, district, transaction-behaviour, standing-order and loan fields.
It is the table the generative models will learn from. Behavioural features use only
data from before a reference date (the loan date, or the end of the data for accounts
without a loan), so nothing that happened after a loan was granted leaks into the default
label.

## SQL exploration

[`notebooks/01_sql_eda.ipynb`](notebooks/01_sql_eda.ipynb) answers five questions with
SQL (joins, GROUP BY, CTEs, window functions). Main findings:

- 11.1% of loans default, so accuracy is a misleading metric here.
- Default rates by region range from 1.6% to 15.8%, but the 95% intervals overlap:
  there are too few loans per region to show a regional effect.
- Before the loan, 36% of defaulters had a negative balance at least once, against 0% of
  borrowers who repaid.

## Ingestion to the data lake

`src/synthbank/ingest/extract.py` copies the `core` tables to Parquet in a data lake,
either a local folder or `s3://bucket/prefix`. Both backends share one small interface
(`ingest/lake.py`).

```
raw/<table>/ingest_date=YYYY-MM-DD/part-full.parquet          small tables, daily snapshot
raw/trans/ingest_date=YYYY-MM-DD/part-<from>_<to>.parquet     transactions, incremental
_state/watermarks/trans.json                                  last transaction date loaded
_state/runs/ingest_date=YYYY-MM-DD/<run_at>.json              row counts per run
```

- **Incremental:** only transactions newer than the watermark are extracted.
- **Idempotent:** every file name comes from the data it holds, so re-running a day
  overwrites the same files instead of adding copies. The watermark is saved only after
  the data file is written, so a run that crashes in between is simply repeated.
- Column types survive the trip (dates stay dates, money stays `decimal(12,2)`).

Measured on the full dataset, local lake. `--as-of` caps the data at a date, which
simulates a source that keeps receiving new rows:

| Run | Transactions extracted | Time |
|---|---:|---:|
| Initial load, `--as-of 1997-12-31` | 734,043 | 4.4 s |
| Next day, incremental | 322,277 | 2.1 s |
| Same day again | 0 | |
| Total in the lake | 1,056,320, no duplicates | |

The whole lake is 20 MB of Parquet. Tests run the extractor against a local folder and
against S3 mocked with moto, so CI needs no AWS account.

Known limitation: the watermark is the transaction date, which works because Berka
transactions never arrive late. A real source should use an insert or update timestamp
(or change data capture), since a row that arrives late for an already-loaded date
would be missed.

## Baseline models and evaluation

The modelling table is one row per **loan account** from `core.account_features`
(682 rows, 26 columns, target `loan_default`). It is split 80/20, stratified on
default; generators never see the 137 test rows. Every model uses one interface
(`fit`, `sample`, `save`, `load`) in `src/synthbank/models/`:

- **independent**: each column sampled on its own from the real values. A floor:
  perfect single columns, no relations between them.
- **gaussian_copula**: SDV's Gaussian copula with kernel-density marginals (chosen on
  training-set fidelity: mean KS 0.065 vs 0.201 for the default beta marginals).

`make evaluate` (or `python -m synthbank.evaluation.run`) trains each model with
seeds 0, 1 and 2, scores it on three axes, and writes
[`reports/results.md`](reports/results.md):

- **Fidelity**: KS (numeric) and total variation distance (categorical) per column;
  mean absolute difference of the association matrix (Pearson, Cramér's V, correlation
  ratio); share of rows breaking a business rule; AUC of a classifier telling real from
  synthetic rows.
- **Utility**: train a loan-default classifier on synthetic data, test on the real test
  set (TSTR), compared with training on real data. Logistic regression is the headline
  classifier (fixed before the first run); gradient boosting is in the report too.
  95% CIs come from 1,000 bootstrap resamples of the test set, shared by all models, so
  "vs real" is a paired difference.
- **Privacy**: distance to closest record (median synthetic→train distance over
  median real-test→train distance), exact-copy rate, and a distance-based
  membership-inference attack.

Results (mean over 3 seeds; KS shows the range across seeds):

| Model | Mean KS ↓ | Mean TVD ↓ | Assoc. diff ↓ | Rule violations ↓ | Detection AUC (→0.5) | TSTR ROC-AUC ↑ (95% CI) | vs real (95% CI) | DCR ratio ↑ | Exact copies | MIA AUC (→0.5) | Fit time |
|---|---|---|---|---|---|---|---|---|---|---|---|
| independent | 0.032 (0.028–0.037) | 0.027 | 0.113 | 99.6% | 0.997 | 0.532 (0.449–0.617) | -0.297 (-0.436–-0.143) | 1.31 | 0.0% | 0.449 | 0.0 s |
| gaussian_copula | 0.064 (0.063–0.065) | 0.029 | 0.050 | 99.1% | 0.988 | 0.747 (0.620–0.852) | -0.082 (-0.173–+0.021) | 1.19 | 0.0% | 0.461 | 0.8 s |
| real data (held-out vs train) | 0.058 | 0.050 | 0.068 | 0.0% | 0.474 | 0.829 (0.708–0.934) | — | — | — | — | — |

What this shows:

- **The copula is clearly better than the floor but below real data.** TSTR ROC-AUC
  0.747 vs 0.532 for independent columns and 0.829 for real data. The gap to real data
  (−0.082, 95% CI −0.173 to +0.021) is not significant: the test set has only 15
  defaults, so the intervals are wide.
- **Neither baseline produces realistic loans.** 99% of synthetic rows break
  amount = instalment × duration, and a classifier separates real from synthetic rows
  almost perfectly (AUC ≈ 0.99). Generating the loan amount from the instalment and
  duration, instead of sampling it, is the obvious next fix.
- **No sign of leakage** for either baseline: no exact copies, synthetic rows are no
  closer to training customers than new real customers are (DCR ratio > 1), and the
  membership attack is at chance (AUC 0.45–0.46). These are empirical tests, not a
  formal privacy guarantee.
- Fidelity is measured against the training rows, so the independent sampler, which
  resamples them column by column, scores best on single columns by construction.
- The "real data (held-out vs train)" row is the noise floor: two real samples of
  this size already differ by mean KS 0.058, so the copula's 0.064 is close to it.

## Run locally

Needs Docker and Python 3.11+.

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
make install
# put the 8 Berka files (*.asc or *.csv) in data/raw/
make local        # starts Postgres in Docker, creates the schema, loads the data
make extract      # Postgres -> Parquet in ./lake
make evaluate     # baselines x 3 seeds -> reports/results.md (about 1 minute)
make test         # unit, load, constraint and feature-view tests
pip install -e ".[notebook]"   # to run the exploration notebook
```

## Repository layout

```
sql/              schema, typed load, analytical views
src/synthbank/    Python package: db loader, ingest, features, models, evaluation
reports/          results table written by make evaluate
tests/            pytest; tests/fixtures/berka_mini is a 3-row-per-table sample
notebooks/        SQL exploration
docs/             design notes, AWS safety
```
