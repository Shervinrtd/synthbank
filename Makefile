.PHONY: install local db-up db-down db-reset load extract evaluate test lint fmt

PY ?= python

install:          ## install the package and dev tools
	$(PY) -m pip install -e ".[dev]"

db-up:            ## start local Postgres and wait until it is healthy
	docker compose up -d --wait postgres

db-down:          ## stop local Postgres (data volume is kept)
	docker compose down

db-reset:         ## stop Postgres and delete its data volume
	docker compose down -v

load: db-up       ## create the schema and load data/raw/*.asc into Postgres
	$(PY) -m synthbank.db --data-dir data/raw

extract:          ## extract Postgres tables to Parquet in ./lake
	$(PY) -m synthbank.ingest.extract --lake lake

evaluate:         ## train the baselines (3 seeds) and write reports/results.md
	$(PY) -m synthbank.evaluation.run

local: load       ## everything needed to work locally

test:
	$(PY) -m pytest

lint:
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .

fmt:
	$(PY) -m ruff check --fix .
	$(PY) -m ruff format .
