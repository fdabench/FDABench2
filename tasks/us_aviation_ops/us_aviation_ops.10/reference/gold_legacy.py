import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

TASK_ID = "us_aviation_ops.10"
DB = f"{_DATA_ROOT}/us_aviation_ops/output/duckdb/us_aviation_ops.duckdb"

os.chdir(f"{_DATA_ROOT}/us_aviation_ops")
con = duckdb.connect(DB, read_only=True)

primary = con.execute("""
WITH endpoints AS (
    SELECT origin AS endpoint FROM fact_t100_segment
    UNION ALL
    SELECT dest AS endpoint FROM fact_t100_segment
), covered AS (
    SELECT e.endpoint, x.airport_iata AS matched_code
    FROM endpoints e
    LEFT JOIN xw_airport_codes x ON e.endpoint = x.airport_iata
)
SELECT
    COUNT(*)::BIGINT AS endpoint_values,
    COUNT(*) FILTER (WHERE matched_code IS NULL)::BIGINT AS unmatched_endpoint_values,
    ROUND(COUNT(*) FILTER (WHERE matched_code IS NULL)::DOUBLE / NULLIF(COUNT(*), 0), 4) AS unmatched_share
FROM covered
""").fetchone()
endpoint_values, unmatched_endpoint_values, unmatched_share = primary

scope_verdict = "national_lookup" if unmatched_share <= 0.5 else "not_national_lookup"

total_check = con.execute("""
SELECT
  (SELECT COUNT(*) FROM fact_t100_segment) * 2 AS endpoint_rows,
  (SELECT COUNT(*) FROM fact_t100_segment s JOIN xw_airport_codes x ON s.origin = x.airport_iata)
  + (SELECT COUNT(*) FROM fact_t100_segment s JOIN xw_airport_codes x ON s.dest = x.airport_iata)
    AS matched_rows
""").fetchone()
endpoint_rows_check, matched_rows_check = total_check
assert endpoint_values == endpoint_rows_check
assert unmatched_endpoint_values == endpoint_rows_check - matched_rows_check

naive_inner_rows = matched_rows_check
naive_unmatched = 0
naive_share = 0.0
assert naive_inner_rows != endpoint_values
assert naive_unmatched != unmatched_endpoint_values
assert naive_share != unmatched_share

duplicate_endpoint_rows = con.execute("""
WITH endpoints AS (
    SELECT origin AS endpoint FROM fact_t100_segment
    UNION ALL
    SELECT dest AS endpoint FROM fact_t100_segment
)
SELECT COUNT(*)::BIGINT - COUNT(DISTINCT endpoint)::BIGINT FROM endpoints
""").fetchone()[0]
assert duplicate_endpoint_rows > 0

assert endpoint_values == 2558
assert unmatched_endpoint_values == 2533
assert unmatched_share == 0.9902
assert scope_verdict == "not_national_lookup"

answer = {
    "endpoint_values": int(endpoint_values),
    "endpoint_context_gap_entries": int(unmatched_endpoint_values),
    "unmatched_share": float(unmatched_share),
    "scope_verdict": scope_verdict,
}
fingerprints = {
    "endpoint_total_rows": {"correct": int(endpoint_values), "naive": int(naive_inner_rows), "tol": 0, "context": "rows"},
    "crosswalk_matched_rows": {"correct": int(matched_rows_check), "naive": None, "tol": 0, "context": "matched"},
    "crosswalk_unmatched_rows": {"correct": int(unmatched_endpoint_values), "naive": int(naive_unmatched), "tol": 0, "context": "rows"},
    "crosswalk_unmatched_fraction": {"correct": float(unmatched_share), "naive": float(naive_share), "tol": 0.00005, "context": "fraction"},
    "endpoint_duplicate_rows": {"correct": int(duplicate_endpoint_rows), "naive": None, "tol": 0, "context": "duplicates"},
}
print(json.dumps({"task_id": TASK_ID, "answer": answer, "cross_check": "agree:outer_join_vs_direct_matched_counts", "fingerprints": fingerprints}, separators=(",", ":")))
