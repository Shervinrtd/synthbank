"""Load the Berka source files into PostgreSQL.

Steps: create the schema (sql/01_schema.sql), COPY each source file into
raw.<table> as text, cast and decode into core.* (sql/02_load.sql), then
create the analytical views (sql/03_views.sql).

Usage:
    python -m synthbank.db --data-dir data/raw
"""

from __future__ import annotations

import argparse
import csv
import logging
import os
from pathlib import Path

import psycopg

log = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[2]
SQL_DIR = REPO_ROOT / "sql"

# Source tables, parents first. The file for each table is <name>.asc or <name>.csv.
TABLES = ["district", "client", "account", "disp", "card", "loan", "order", "trans"]

DEFAULT_DSN = "postgresql://synthbank:synthbank@localhost:5432/synthbank"


def dsn() -> str:
    return os.environ.get("DATABASE_URL", DEFAULT_DSN)


def run_sql_file(conn: psycopg.Connection, path: Path) -> None:
    log.info("running %s", path.name)
    conn.execute(path.read_text(encoding="utf-8"))


def find_source_file(data_dir: Path, table: str) -> Path:
    for ext in (".asc", ".csv"):
        candidate = data_dir / f"{table}{ext}"
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"no {table}.asc or {table}.csv in {data_dir}")


def detect_delimiter(path: Path) -> str:
    """The original files use ';'; some mirrors re-save them with ','."""
    with path.open(encoding="utf-8", newline="") as f:
        header = f.readline()
    return csv.Sniffer().sniff(header, delimiters=";,").delimiter


def copy_raw(conn: psycopg.Connection, table: str, path: Path) -> int:
    delimiter = detect_delimiter(path)
    target = f'raw."{table}"'
    sql = (
        f"COPY {target} FROM STDIN "
        f"WITH (FORMAT csv, HEADER true, DELIMITER '{delimiter}', QUOTE '\"')"
    )
    with conn.cursor() as cur, cur.copy(sql) as copy, path.open("rb") as f:
        while chunk := f.read(1 << 20):
            copy.write(chunk)
    (count,) = conn.execute(f"SELECT count(*) FROM {target}").fetchone()
    log.info("raw.%s: %d rows from %s", table, count, path.name)
    return count


def load(data_dir: Path, conninfo: str | None = None) -> dict[str, int]:
    """Rebuild both schemas and load every table. Returns core row counts."""
    with psycopg.connect(conninfo or dsn(), autocommit=True) as conn:
        run_sql_file(conn, SQL_DIR / "01_schema.sql")
        for table in TABLES:
            copy_raw(conn, table, find_source_file(data_dir, table))
        run_sql_file(conn, SQL_DIR / "02_load.sql")
        run_sql_file(conn, SQL_DIR / "03_views.sql")
        core_names = {"order": "payment_order"}
        counts = {}
        for table in TABLES:
            name = core_names.get(table, table)
            (counts[name],) = conn.execute(f"SELECT count(*) FROM core.{name}").fetchone()
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data-dir", type=Path, default=REPO_ROOT / "data" / "raw")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    for table, n in load(args.data_dir).items():
        print(f"core.{table:<14} {n:>9,}")


if __name__ == "__main__":
    main()
