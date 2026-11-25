import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

TASK_ID = "us_aviation_ops.16"
DB = f"{_DATA_ROOT}/us_aviation_ops/output/duckdb/us_aviation_ops.duckdb"

os.chdir(f"{_DATA_ROOT}/us_aviation_ops")
con = duckdb.connect(DB, read_only=True)
con.execute("PRAGMA threads=32")

primary = con.execute("""
WITH scoped AS (
    SELECT
        try_cast(DepDelay AS DOUBLE) AS signed_dep,
        try_cast(DepDelayMinutes AS DOUBLE) AS clamped_dep
    FROM flight_event_bts_ontime
    WHERE try_cast(Year AS INTEGER) BETWEEN 2023 AND 2025
)
SELECT
    COUNT(*)::BIGINT AS total_rows,
    COUNT(signed_dep)::BIGINT AS eligible_rows,
    AVG(signed_dep) AS signed_mean,
    AVG(clamped_dep) AS clamped_mean,
    COUNT(*) FILTER (WHERE signed_dep < 0)::BIGINT AS early_rows,
    SUM(COALESCE(signed_dep, 0.0)) / COUNT(*) AS zero_filled_signed_mean,
    SUM(signed_dep) / NULLIF(COUNT(signed_dep), 0) AS explicit_signed_mean
FROM scoped
""").fetchone()

total_rows, eligible_rows, signed_mean, clamped_mean, early_rows, zero_filled_signed_mean, explicit_signed_mean = primary

cross = con.execute("""
WITH observed AS (
    SELECT try_cast(DepDelay AS DOUBLE) AS signed_dep
    FROM flight_event_bts_ontime
    WHERE try_cast(Year AS INTEGER) BETWEEN 2023 AND 2025
      AND try_cast(DepDelay AS DOUBLE) IS NOT NULL
)
SELECT SUM(signed_dep) / COUNT(*) FROM observed
""").fetchone()[0]

assert total_rows == 20928579
assert eligible_rows == 20652489
assert early_rows == 11975352
assert total_rows - eligible_rows == 276090
assert abs(signed_mean - 12.842727576322641) < 1e-9
assert abs(clamped_mean - 16.14010582453282) < 1e-9
assert abs(cross - signed_mean) < 1e-12
assert abs(explicit_signed_mean - signed_mean) < 1e-12
assert abs(zero_filled_signed_mean - signed_mean) > 1e-3
assert abs(clamped_mean - signed_mean) > 1e-3

answer = {
    "average_departure_difference": round(float(signed_mean), 4),
    "eligible_flights": int(eligible_rows),
}

fingerprints = {
    "review_scope_rows": {
        "correct": int(total_rows), "naive": None, "tol": 0, "context": "rows"
    },
    "observed_departure_rows": {
        "correct": int(eligible_rows), "naive": int(total_rows), "tol": 0, "context": "flights"
    },
    "missing_departure_rows": {
        "correct": int(total_rows - eligible_rows), "naive": 0, "tol": 0, "context": "missing"
    },
    "early_signed_departure_rows": {
        "correct": int(early_rows), "naive": 0, "tol": 0, "context": "early"
    },
    "signed_departure_mean_minutes": {
        "correct": float(signed_mean), "naive": float(clamped_mean), "tol": 1e-9, "context": "minutes"
    },
    "zero_filled_signed_mean_minutes": {
        "correct": float(signed_mean), "naive": float(zero_filled_signed_mean), "tol": 1e-9, "context": "minutes"
    },
}

print(json.dumps({
    "task_id": TASK_ID,
    "answer": answer,
    "cross_check": "agree:AVG_vs_explicit_sum_count",
    "fingerprints": fingerprints,
}, separators=(",", ":")))
