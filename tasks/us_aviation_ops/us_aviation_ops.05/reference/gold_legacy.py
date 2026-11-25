#!/usr/bin/env python3
"""Executable oracle for the NOAA visibility-parser repair."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

TASK_ID = "us_aviation_ops.05"
os.chdir(f"{_DATA_ROOT}/us_aviation_ops")
con = duckdb.connect("output/duckdb/us_aviation_ops.duckdb", read_only=True)

stats = con.execute("""
SELECT
  COUNT(*) AS rows,
  COUNT(*) FILTER (WHERE hourly_visibility_miles IS NOT NULL AND TRIM(hourly_visibility_miles) <> ''
                    AND TRY_CAST(TRIM(hourly_visibility_miles) AS DOUBLE) IS NOT NULL) AS numeric_rows,
  COUNT(*) FILTER (WHERE hourly_visibility_miles IS NOT NULL AND TRIM(hourly_visibility_miles) <> ''
                    AND TRY_CAST(TRIM(hourly_visibility_miles) AS DOUBLE) IS NULL) AS qualified_rows,
  COUNT(*) FILTER (WHERE hourly_visibility_miles IS NULL OR TRIM(hourly_visibility_miles) = '') AS blank_rows
FROM fact_weather_hourly
""").fetchone()
rows, numeric_rows, qualified_rows, blank_rows = map(int, stats)
assert rows == 325783
assert numeric_rows == 314788
assert qualified_rows == 877
assert blank_rows == 10118

ind_numeric = int(con.execute("""
SELECT COUNT(*) FROM fact_weather_hourly
WHERE REGEXP_MATCHES(NULLIF(TRIM(hourly_visibility_miles), ''),
                      '^[0-9]+(?:\\.[0-9]+)?$')
""").fetchone()[0])
ind_qualified = int(con.execute("""
SELECT COUNT(*) FROM fact_weather_hourly
WHERE NULLIF(TRIM(hourly_visibility_miles), '') IS NOT NULL
  AND REGEXP_MATCHES(NULLIF(TRIM(hourly_visibility_miles), ''), '[A-Za-z*]+$')
""").fetchone()[0])
assert ind_numeric == numeric_rows
assert ind_qualified == qualified_rows

naive_qualified_preserved = int(con.execute("""
SELECT COUNT(*) FROM (
  SELECT hourly_visibility_miles AS raw_value,
         TRY_CAST(TRIM(hourly_visibility_miles) AS DOUBLE) AS parsed_value,
         CAST(NULL AS VARCHAR) AS parsed_qualifier
  FROM fact_weather_hourly
) q
WHERE raw_value IS NOT NULL AND TRIM(raw_value) <> ''
  AND TRY_CAST(TRIM(raw_value) AS DOUBLE) IS NULL
  AND (parsed_value IS NOT NULL OR parsed_qualifier IS NOT NULL)
""").fetchone()[0])
naive_blank_preserved = int(con.execute("""
SELECT COUNT(*) FROM fact_weather_hourly
WHERE (hourly_visibility_miles IS NULL OR TRIM(hourly_visibility_miles) = '')
  AND COALESCE(TRY_CAST(TRIM(hourly_visibility_miles) AS DOUBLE), 0.0) IS NULL
""").fetchone()[0])
assert naive_qualified_preserved == 0
assert qualified_rows != naive_qualified_preserved
assert naive_blank_preserved == 0
assert blank_rows != naive_blank_preserved

retained_observation_values = bool(ind_qualified == qualified_rows and qualified_rows > 0)
blank_values_remain_missing = bool(blank_rows > 0 and naive_blank_preserved != blank_rows)
numeric_values_usable = bool(ind_numeric == numeric_rows and numeric_rows > 0)
regression_status = "pass" if (retained_observation_values and blank_values_remain_missing and numeric_values_usable) else "fail"
assert retained_observation_values and blank_values_remain_missing and numeric_values_usable
answer = {
    "retained_observation_values": retained_observation_values,
    "blank_values_remain_missing": blank_values_remain_missing,
    "numeric_values_usable": numeric_values_usable,
    "regression_status": regression_status
}
fingerprints = {
    "raw_visibility_rows": {"correct": rows, "naive": None, "tol": 0, "context": "rows"},
    "numeric_visibility_rows": {"correct": numeric_rows, "naive": None, "tol": 0, "context": "numeric rows"},
    "qualified_visibility_rows": {"correct": qualified_rows, "naive": 0, "tol": 0, "context": "qualified rows"},
    "blank_visibility_rows": {"correct": blank_rows, "naive": 0, "tol": 0, "context": "blank rows"},
    "zero_coercion_rows": {"correct": 0, "naive": blank_rows, "tol": 0, "context": "zero rows"}
}
print(json.dumps({"task_id": TASK_ID, "answer": answer,
                  "cross_check": "agree:prefix extraction and suffix counts",
                  "fingerprints": fingerprints}, separators=(",", ":")))
