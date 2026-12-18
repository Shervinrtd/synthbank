"""Extractor: Postgres -> Parquet in the lake. S3 is mocked with moto, so no AWS needed."""

import datetime as dt
import io
import json

import boto3
import pyarrow.parquet as pq
import pytest
from moto import mock_aws

from synthbank.ingest import extract
from synthbank.ingest.lake import LocalLake, S3Lake, open_lake

DAY1 = dt.date(2026, 12, 18)
DAY2 = dt.date(2026, 12, 19)
BUCKET = "synthbank-test"


@pytest.fixture(autouse=True)
def aws_env(monkeypatch):
    """Fake credentials and region so nothing can reach a real AWS account."""
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "eu-south-1")
    monkeypatch.delenv("AWS_PROFILE", raising=False)


@pytest.fixture
def s3_lake():
    with mock_aws():
        client = boto3.client("s3", region_name="eu-south-1")
        client.create_bucket(
            Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "eu-south-1"}
        )
        yield S3Lake(BUCKET, "synthbank", client=client)


@pytest.fixture(params=["local", "s3"])
def lake(request, tmp_path):
    """Every extractor test runs against both backends."""
    if request.param == "local":
        return LocalLake(tmp_path / "lake")
    return request.getfixturevalue("s3_lake")


def read_table(lake, key):
    return pq.read_table(io.BytesIO(lake.get(key)))


def all_trans_ids(lake):
    ids = []
    for key in lake.list("raw/trans/"):
        ids += read_table(lake, key).column("trans_id").to_pylist()
    return ids


def test_full_load_writes_every_table(loaded_db, conninfo, lake):
    results = extract.run(lake, conninfo, ingest_date=DAY1)
    rows = {r.table: r.rows for r in results}
    assert rows == {
        "district": 3,
        "client": 3,
        "account": 2,
        "disp": 3,
        "card": 1,
        "loan": 2,
        "payment_order": 3,
        "trans": 5,
    }
    assert "raw/loan/ingest_date=2026-12-18/part-full.parquet" in lake.list("raw/loan/")


def test_parquet_keeps_types(loaded_db, conninfo, lake):
    extract.run(lake, conninfo, ingest_date=DAY1)
    schema = read_table(lake, "raw/loan/ingest_date=2026-12-18/part-full.parquet").schema
    assert str(schema.field("granted_date").type) == "date32[day]"
    assert str(schema.field("payments").type) == "decimal128(10, 2)"
    assert str(schema.field("is_default").type) == "bool"


def test_incremental_extracts_only_new_rows(loaded_db, conninfo, lake):
    # Cut-off on a date that has rows, so an off-by-one (>= instead of >) would
    # extract the 1993-01-02 row twice.
    first = extract.run(lake, conninfo, ingest_date=DAY1, as_of=dt.date(1993, 1, 2))
    assert first[-1].rows == 3  # 1993-01-01 (x2) and 1993-01-02
    assert extract.read_watermark(lake) == dt.date(1993, 1, 2)

    second = extract.run(lake, conninfo, ingest_date=DAY2)
    assert second[-1].rows == 2  # 1993-01-31 and 1994-01-01
    assert second[-1].key.endswith("part-1993-01-02_1994-01-01.parquet")
    assert extract.read_watermark(lake) == dt.date(1994, 1, 1)
    assert sorted(all_trans_ids(lake)) == [3592, 171812, 207264, 695247, 900001]


def test_rerun_same_day_adds_no_duplicates(loaded_db, conninfo, lake):
    extract.run(lake, conninfo, ingest_date=DAY1)
    keys_before = [k for k in lake.list("raw/") if not k.startswith("_state")]
    again = extract.run(lake, conninfo, ingest_date=DAY1)
    assert again[-1].rows == 0 and again[-1].key is None
    assert lake.list("raw/") == keys_before
    ids = all_trans_ids(lake)
    assert len(ids) == len(set(ids)) == 5


def test_crash_before_watermark_is_saved_is_safe(loaded_db, conninfo, lake):
    # Simulate a run that wrote the data file but died before saving the watermark.
    extract.run(lake, conninfo, ingest_date=DAY1)
    lake.delete(extract.WATERMARK_KEY)
    extract.run(lake, conninfo, ingest_date=DAY1)
    ids = all_trans_ids(lake)
    assert len(ids) == len(set(ids)) == 5  # same range -> same key -> overwritten


def test_every_run_writes_a_manifest(loaded_db, conninfo, lake):
    extract.run(lake, conninfo, ingest_date=DAY1)
    (key,) = lake.list("_state/runs/ingest_date=2026-12-18/")
    manifest = json.loads(lake.get(key))
    assert {t["table"] for t in manifest["tables"]} == set(extract.SNAPSHOT_TABLES) | {"trans"}


def test_open_lake_picks_backend():
    assert isinstance(open_lake("./lake"), LocalLake)
    assert isinstance(open_lake(r"C:\lake"), LocalLake)
    with mock_aws():
        lake = open_lake("s3://bucket/prefix")
    assert isinstance(lake, S3Lake) and lake.uri == "s3://bucket/prefix/"
