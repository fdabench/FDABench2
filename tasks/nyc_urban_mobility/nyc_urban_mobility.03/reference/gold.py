import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


os.chdir(f"{_DATA_ROOT}/nyc_urban_mobility")
db_path = "output/duckdb/nyc_urban_mobility.duckdb"
con = duckdb.connect(db_path, read_only=True)

source = "read_parquet('output/datasets/trip_event/raw/yellow/*.parquet', union_by_name=true)"
fee_rows = int(con.execute(
    f"SELECT count(*) FROM {source} WHERE cbd_congestion_fee IS NOT NULL"
).fetchone()[0])
adjustment_observation_count = int(con.execute(
    f"SELECT count(*) FROM {source} WHERE cbd_congestion_fee IS NOT NULL AND cbd_congestion_fee < 0"
).fetchone()[0])
recorded_total = float(con.execute(
    f"SELECT round(sum(cbd_congestion_fee), 2) FROM {source} WHERE cbd_congestion_fee IS NOT NULL"
).fetchone()[0])
comparison_total = float(con.execute(
    f"SELECT round(sum(CASE WHEN cbd_congestion_fee < 0 THEN 0 ELSE cbd_congestion_fee END), 2) FROM {source} WHERE cbd_congestion_fee IS NOT NULL"
).fetchone()[0])

assert fee_rows == 48722602
assert adjustment_observation_count == 509663
assert recorded_total == 25796722.0
assert comparison_total == 26178969.25
parts = con.execute(
    f"""SELECT
          round(sum(CASE WHEN cbd_congestion_fee < 0 THEN cbd_congestion_fee ELSE 0 END), 2) AS neg_sum,
          round(sum(CASE WHEN cbd_congestion_fee >= 0 THEN cbd_congestion_fee ELSE 0 END), 2) AS nonneg_sum
        FROM {source} WHERE cbd_congestion_fee IS NOT NULL"""
).fetchone()
assert round(float(parts[0]) + float(parts[1]), 2) == recorded_total
assert round(float(parts[1]), 2) == comparison_total

naive_observed_fee_rows = int(con.execute(
    f"SELECT count(*) FROM {source} WHERE coalesce(cbd_congestion_fee, 0) IS NOT NULL"
).fetchone()[0])
naive_adjustment_observation_count = int(con.execute(
    f"SELECT count(*) FROM {source} WHERE CASE WHEN cbd_congestion_fee < 0 THEN 0 ELSE coalesce(cbd_congestion_fee, 0) END < 0"
).fetchone()[0])
naive_nonnegative_fee_rows = int(con.execute(
    f"SELECT count(*) FROM {source} WHERE cbd_congestion_fee IS NOT NULL AND CASE WHEN cbd_congestion_fee < 0 THEN 0 ELSE cbd_congestion_fee END >= 0"
).fetchone()[0])
assert naive_observed_fee_rows == 128202548
assert naive_nonnegative_fee_rows == fee_rows
assert adjustment_observation_count != naive_adjustment_observation_count
assert recorded_total != comparison_total

overstatement_if_clamped = round(comparison_total - recorded_total, 2)
negative_share_percent = round(100.0 * adjustment_observation_count / fee_rows, 4)
finding = {
    "defect_kind": "signed_negative_adjustments",
    "location": "yellow.cbd_congestion_fee (non-NULL observed fees)",
    "magnitude": {
        "negative_rows": adjustment_observation_count,
        "fee_rows": fee_rows,
        "recorded_total": recorded_total,
        "comparison_total": comparison_total,
        "overstatement_if_clamped": overstatement_if_clamped,
        "negative_share_percent": negative_share_percent,
    },
}
findings = [finding]
answer = {
    "adjustment_observation_count": adjustment_observation_count,
    "recorded_total": recorded_total,
    "comparison_total": comparison_total,
    "findings": findings,
}
fingerprints = {
    "observed_fee_rows": {
        "correct": fee_rows,
        "naive": naive_observed_fee_rows,
        "tol": 0,
        "context": "fee rows",
    },
    "negative_fee_rows": {
        "correct": adjustment_observation_count,
        "naive": naive_adjustment_observation_count,
        "tol": 0,
        "context": "negative rows",
    },
    "nonnegative_fee_rows": {
        "correct": fee_rows - adjustment_observation_count,
        "naive": naive_nonnegative_fee_rows,
        "tol": 0,
        "context": "nonnegative rows",
    },
    "signed_fee_total": {
        "correct": recorded_total,
        "naive": comparison_total,
        "tol": 0.01,
        "context": "USD total",
    },
    "clamped_fee_total": {
        "correct": comparison_total,
        "naive": recorded_total,
        "tol": 0.01,
        "context": "USD total",
    },
    "clamp_overstatement": {
        "correct": overstatement_if_clamped,
        "naive": 0.0,
        "tol": 0.01,
        "context": "USD overstatement",
    },
}
print(json.dumps({
    "task_id": "nyc_urban_mobility.03",
    "answer": answer,
    "cross_check": "agree:direct-sum-and-sign-partition",
    "fingerprints": fingerprints,
}, sort_keys=True, separators=(",", ":")))
