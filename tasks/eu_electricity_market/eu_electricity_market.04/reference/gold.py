#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
__TASKDIR__ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
import duckdb

TASK_ID = "eu_electricity_market.04"
SCENARIO_ROOT = f"{_DATA_ROOT}/eu_electricity_market"
DB = os.path.join(SCENARIO_ROOT, "output/duckdb/eu_electricity_market.duckdb")
ARTIFACT = os.path.join(__TASKDIR__, "./reference/country_price_allocation.parquet")

os.chdir(SCENARIO_ROOT)
con = duckdb.connect(DB, read_only=True)

primary = con.execute("""
WITH hours AS (
    SELECT ts_utc FROM dim_time_hour WHERE year = 2024
), bridge AS (
    SELECT bidding_zone_id AS zone, country_iso2 AS country,
           CAST(share_pct AS DOUBLE) AS share_pct
    FROM bridge_zone_country
), prices AS (
    SELECT bidding_zone_id AS zone, ts_utc,
           day_ahead_price_eur_mwh AS price_eur_mwh
    FROM fact_price_hourly WHERE year = 2024
), allocation AS (
    SELECT h.ts_utc, b.zone, b.country, b.share_pct,
           p.price_eur_mwh,
           CASE WHEN p.price_eur_mwh IS NULL THEN NULL
                ELSE p.price_eur_mwh * b.share_pct / 100.0 END AS allocated_price_eur_mwh
    FROM hours h CROSS JOIN bridge b
    LEFT JOIN prices p USING (zone, ts_utc)
)
SELECT
    COUNT(*)::BIGINT AS allocation_rows,
    COUNT(*) FILTER (WHERE price_eur_mwh IS NULL)::BIGINT AS missing_price_rows,
    COUNT(*) FILTER (WHERE allocated_price_eur_mwh IS NOT NULL)::BIGINT AS non_null_allocated_rows,
    ROUND(SUM(allocated_price_eur_mwh) FILTER (WHERE zone = 'DE-LU'), 2) AS de_lu_weighted_sum,
    ROUND(SUM(price_eur_mwh) FILTER (WHERE zone = 'DE-LU') * 2, 2) AS de_lu_unweighted_sum
FROM allocation
""").fetchone()
allocation_rows, missing_price_rows, non_null_allocated_rows, de_lu_weighted_sum, de_lu_unweighted_sum = primary

key_diag = con.execute("""
WITH hours AS (SELECT ts_utc FROM dim_time_hour WHERE year = 2024),
bridge AS (
    SELECT bidding_zone_id AS zone, country_iso2 AS country
    FROM bridge_zone_country
), keys AS (
    SELECT h.ts_utc, b.zone, b.country
    FROM hours h CROSS JOIN bridge b
)
SELECT COUNT(*)::BIGINT - COUNT(DISTINCT (ts_utc, zone, country))::BIGINT,
       COUNT(*)::BIGINT - COUNT(DISTINCT (ts_utc, zone))::BIGINT
FROM keys
""").fetchone()
duplicate_key_rows, duplicate_zone_hour_rows = key_diag

recon = con.execute("""
WITH sums AS (
    SELECT bidding_zone_id AS zone, SUM(CAST(share_pct AS DOUBLE)) AS share_sum
    FROM bridge_zone_country
    GROUP BY bidding_zone_id
)
SELECT COUNT(*)::BIGINT, COUNT(*) FILTER (WHERE ABS(share_sum - 100.0) > 1e-9)::BIGINT,
       MIN(share_sum), MAX(share_sum)
FROM sums
""").fetchone()
zone_count, bad_zone_count, min_zone_share, max_zone_share = recon
reconciliation_ok = bool(zone_count == 10 and bad_zone_count == 0 and
                          abs(min_zone_share - 100.0) < 1e-9 and abs(max_zone_share - 100.0) < 1e-9)
de_lu_share_sum, naive_de_lu_share_sum = con.execute("""
SELECT
  (SELECT SUM(CAST(share_pct AS DOUBLE)) FROM bridge_zone_country WHERE bidding_zone_id = 'DE-LU'),
  (SELECT COUNT(*) * 100.0 FROM bridge_zone_country WHERE bidding_zone_id = 'DE-LU')
""").fetchone()

hours_n = con.execute("SELECT COUNT(*) FROM dim_time_hour WHERE year = 2024").fetchone()[0]
bridge_edges = con.execute("SELECT COUNT(*) FROM bridge_zone_country").fetchone()[0]
zone_price_rows = con.execute("SELECT COUNT(*) FROM fact_price_hourly WHERE year = 2024").fetchone()[0]
assert allocation_rows == hours_n * bridge_edges
assert missing_price_rows == hours_n * 10 - zone_price_rows
assert non_null_allocated_rows == allocation_rows - missing_price_rows
assert hours_n * 10 != zone_price_rows
assert non_null_allocated_rows != allocation_rows
assert allocation_rows == 96624
assert missing_price_rows == 1
assert non_null_allocated_rows == 96623
assert reconciliation_ok is True
assert de_lu_share_sum == 100.0
assert naive_de_lu_share_sum == 200.0
assert de_lu_share_sum != naive_de_lu_share_sum
assert de_lu_weighted_sum == 689651.76
assert de_lu_unweighted_sum == 2758607.04
assert de_lu_unweighted_sum != de_lu_weighted_sum
assert duplicate_key_rows == 0
assert duplicate_zone_hour_rows == 8784

artifact_rows = con.execute(
    "SELECT COUNT(*) FROM read_parquet(?)", [ARTIFACT]
).fetchone()[0]
assert artifact_rows == allocation_rows

answer = {
    "artifact_path": "submission/04/country_price_allocation.parquet",
    "coverage_gap_rows": int(missing_price_rows),
    "reconciliation_ok": reconciliation_ok,
}
fingerprints = {
    "zone_hours_dense": {"correct": int(hours_n * 10), "naive": int(zone_price_rows), "tol": 0, "context": "zone-hours"},
    "allocation_rows": {"correct": int(allocation_rows), "naive": None, "tol": 0, "context": "rows"},
    "missing_price_rows": {"correct": int(missing_price_rows), "naive": 0, "tol": 0, "context": "NULL prices"},
    "non_null_allocated_rows": {"correct": int(non_null_allocated_rows), "naive": int(allocation_rows), "tol": 0, "context": "allocated rows"},
    "de_lu_share_reconciliation_pct": {"correct": float(de_lu_share_sum), "naive": float(naive_de_lu_share_sum), "tol": 0.0, "context": "share percent"},
    "de_lu_weighted_sum_eur_mwh": {"correct": float(de_lu_weighted_sum), "naive": float(de_lu_unweighted_sum), "tol": 0.01, "context": "EUR/MWh sum"},
    "duplicate_allocation_keys": {"correct": int(duplicate_key_rows), "naive": int(duplicate_zone_hour_rows), "tol": 0, "context": "duplicate keys"},
}
print(json.dumps({"task_id": TASK_ID, "answer": answer,
                  "cross_check": "agree:dense-spine-counts-and-independent-bridge-reconciliation",
                  "fingerprints": fingerprints}, separators=(",", ":")))
