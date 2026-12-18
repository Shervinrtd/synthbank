# SynthBank

Privacy-safe synthetic banking data on AWS. Banks keep customer data in relational
databases but GDPR stops them handing it to developers or analysts. SynthBank ingests a
relational bank database, catalogs and quality-checks it, trains generative models that
produce synthetic tables, and measures whether that data is useful and leaks no real
customers.

> **Status: phase 1 (relational database) in progress.** Sections below describe only
> what is built. Results, architecture and cost will be added as each phase is finished
> and measured.

## Dataset

Berka / PKDD'99 Discovery Challenge "financial" dataset: anonymised records of a Czech
bank from the 1990s, 8 linked tables (district, client, account, disp, card, loan, order,
trans). Source and licence: _to be recorded when downloaded_.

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
account, loan status in A–D, positive amounts, and loan duration in {12, 24, 36, 48, 60}.

## Run locally

Needs Docker and Python 3.11+.

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
make install
# put the 8 Berka files (*.asc or *.csv) in data/raw/
make local        # starts Postgres in Docker, creates the schema, loads the data
make test         # unit, load and constraint tests
```

## Repository layout

```
sql/              schema and typed load
src/synthbank/    Python package (db loader now; ingest, features, models, evaluation later)
tests/            pytest; tests/fixtures/berka_mini is a 3-row-per-table sample
docs/             design notes, AWS safety
```
