"""Extract the core tables from PostgreSQL into the lake as Parquet.

Layout:
    raw/<table>/ingest_date=YYYY-MM-DD/part-full.parquet          small tables, full snapshot
    raw/trans/ingest_date=YYYY-MM-DD/part-<from>_<to>.parquet     transactions, incremental
    _state/watermarks/trans.json                                  last trans_date loaded
    _state/runs/ingest_date=YYYY-MM-DD/<run_at>.json              row counts per run

Guarantees:
    - Incremental: trans rows are extracted only if trans_date > watermark.
    - Idempotent: every file key is derived from the data it holds (snapshot date, or
      the watermark range), so a re-run overwrites the same key instead of adding a
      second copy. The watermark is saved only after the data file is written; if a
      run dies in between, the next run re-extracts the same range into the same key.

Usage:
    python -m synthbank.ingest.extract --lake ./lake
    python -m synthbank.ingest.extract --lake s3://my-bucket/synthbank --as-of 1997-12-31
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import logging
from dataclasses import dataclass

import psycopg
import pyarrow as pa
import pyarrow.parquet as pq

from synthbank import db
from synthbank.ingest.lake import Lake, open_lake

log = logging.getLogger(__name__)

SNAPSHOT_TABLES = ["district", "client", "account", "disp", "card", "loan", "payment_order"]
INCREMENTAL_TABLE = "trans"
WATERMARK_KEY = "_state/watermarks/trans.json"
BATCH_ROWS = 100_000

# Postgres type name -> Arrow type. NUMERIC keeps its precision and scale.
_PG_TO_ARROW = {
    "int2": pa.int16(),
    "int4": pa.int32(),
    "int8": pa.int64(),
    "bool": pa.bool_(),
    "date": pa.date32(),
    "text": pa.string(),
    "bpchar": pa.string(),
    "varchar": pa.string(),
}


@dataclass
class TableResult:
    table: str
    key: str | None
    rows: int


def arrow_schema(cur: psycopg.Cursor) -> pa.Schema:
    fields = []
    for col in cur.description:
        type_name = cur.connection.adapters.types.get(col.type_code).name
        if type_name == "numeric":
            arrow_type = pa.decimal128(col.precision or 38, col.scale or 0)
        else:
            arrow_type = _PG_TO_ARROW[type_name]
        fields.append(pa.field(col.name, arrow_type))
    return pa.schema(fields)


def query_to_parquet(conn: psycopg.Connection, sql: str, params=()) -> tuple[bytes, int]:
    """Stream a query into an in-memory Parquet file. Returns (bytes, row count)."""
    buf = io.BytesIO()
    rows = 0
    with conn.cursor(name="extract") as cur:  # server-side cursor: constant memory
        cur.execute(sql, params)
        first = cur.fetchmany(BATCH_ROWS)
        schema = arrow_schema(cur)
        with pq.ParquetWriter(buf, schema, compression="snappy") as writer:
            batch = first
            while batch:
                columns = list(zip(*batch, strict=True))
                writer.write_table(
                    pa.Table.from_arrays(
                        [pa.array(c, type=f.type) for c, f in zip(columns, schema, strict=True)],
                        schema=schema,
                    )
                )
                rows += len(batch)
                batch = cur.fetchmany(BATCH_ROWS)
    return buf.getvalue(), rows


def read_watermark(lake: Lake) -> dt.date | None:
    raw = lake.get(WATERMARK_KEY)
    return dt.date.fromisoformat(json.loads(raw)["trans_date"]) if raw else None


def write_watermark(lake: Lake, value: dt.date) -> None:
    lake.put(WATERMARK_KEY, json.dumps({"trans_date": value.isoformat()}).encode())


def partition(table: str, ingest_date: dt.date) -> str:
    return f"raw/{table}/ingest_date={ingest_date.isoformat()}"


def extract_snapshot(conn, lake: Lake, table: str, ingest_date: dt.date) -> TableResult:
    data, rows = query_to_parquet(conn, f"SELECT * FROM core.{table} ORDER BY 1")
    key = f"{partition(table, ingest_date)}/part-full.parquet"
    lake.put(key, data)
    return TableResult(table, key, rows)


def extract_trans(conn, lake: Lake, ingest_date: dt.date, as_of: dt.date | None) -> TableResult:
    """Rows with watermark < trans_date <= upper, where upper = as_of or the newest date."""
    low = read_watermark(lake)
    (newest,) = conn.execute("SELECT max(trans_date) FROM core.trans").fetchone()
    high = min(as_of, newest) if as_of and newest else newest
    if newest is None or (low is not None and high <= low):
        log.info("trans: nothing new after watermark %s", low)
        return TableResult(INCREMENTAL_TABLE, None, 0)

    data, rows = query_to_parquet(
        conn,
        "SELECT * FROM core.trans "
        "WHERE (%(low)s::date IS NULL OR trans_date > %(low)s) AND trans_date <= %(high)s "
        "ORDER BY trans_date, trans_id",
        {"low": low, "high": high},
    )
    start = low.isoformat() if low else "start"
    key = f"{partition(INCREMENTAL_TABLE, ingest_date)}/part-{start}_{high.isoformat()}.parquet"
    lake.put(key, data)
    write_watermark(lake, high)  # only after the data is safely written
    return TableResult(INCREMENTAL_TABLE, key, rows)


def run(
    lake: Lake,
    conninfo: str | None = None,
    ingest_date: dt.date | None = None,
    as_of: dt.date | None = None,
) -> list[TableResult]:
    ingest_date = ingest_date or dt.datetime.now(dt.UTC).date()
    with psycopg.connect(conninfo or db.dsn()) as conn:
        results = [extract_snapshot(conn, lake, t, ingest_date) for t in SNAPSHOT_TABLES]
        results.append(extract_trans(conn, lake, ingest_date, as_of))

    run_at = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%S%fZ")
    manifest = {
        "ingest_date": ingest_date.isoformat(),
        "as_of": as_of.isoformat() if as_of else None,
        "run_at": run_at,
        "tables": [r.__dict__ for r in results],
    }
    lake.put(
        f"_state/runs/ingest_date={ingest_date.isoformat()}/{run_at}.json",
        json.dumps(manifest, indent=2).encode(),
    )
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lake", required=True, help="local folder or s3://bucket/prefix")
    parser.add_argument(
        "--as-of",
        type=dt.date.fromisoformat,
        help="only extract transactions up to this date (simulates a cut-off)",
    )
    parser.add_argument(
        "--ingest-date", type=dt.date.fromisoformat, help="partition date (default: today, UTC)"
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    lake = open_lake(args.lake)
    for r in run(lake, ingest_date=args.ingest_date, as_of=args.as_of):
        print(f"{r.table:<14} {r.rows:>9,}  {r.key or '(nothing new)'}")
    print(f"watermark: {read_watermark(lake)}")


if __name__ == "__main__":
    main()
