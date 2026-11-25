import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

TASK_ID = "us_respiratory_surveillance.03"
DB = f"{_DATA_ROOT}/us_respiratory_surveillance/output/duckdb/us_respiratory_surveillance.duckdb"

os.chdir(f"{_DATA_ROOT}/us_respiratory_surveillance")
con = duckdb.connect(DB, read_only=True)

weeks_in_2025 = con.execute(
    """
    SELECT COUNT(*)
    FROM dim_mmwr_week
    WHERE mmwr_year = '2025'
    """
).fetchone()[0]
assert weeks_in_2025 == 53

late_week_rows = con.execute(
    """
    SELECT COUNT(*)
    FROM fact_ili_weekly f
    JOIN dim_mmwr_week d
      ON f.mmwr_year = d.mmwr_year AND f.mmwr_week = d.mmwr_week
    WHERE f.mmwr_year = '2025' AND TRY_CAST(d.mmwr_week AS INTEGER) > 52
    """
).fetchone()[0]
assert late_week_rows == 1717

week53_calendar_rows = con.execute(
    """
    SELECT COUNT(*)
    FROM dim_mmwr_week
    WHERE mmwr_year = '2025' AND mmwr_week = '53'
    """
).fetchone()[0]
assert week53_calendar_rows == 1

calendar_join_rows = con.execute(
    """
    SELECT COUNT(*)
    FROM fact_ili_weekly f
    JOIN dim_mmwr_week d
      ON f.mmwr_year = d.mmwr_year AND f.mmwr_week = d.mmwr_week
    WHERE f.mmwr_year = '2025'
    """
).fetchone()[0]
all_2025_rows = con.execute(
    "SELECT COUNT(*) FROM fact_ili_weekly WHERE mmwr_year = '2025'"
).fetchone()[0]
assert calendar_join_rows == all_2025_rows == 227494

direct_week53_rows = con.execute(
    """
    SELECT COUNT(*)
    FROM fact_ili_weekly
    WHERE mmwr_year = '2025' AND mmwr_week = '53'
    """
).fetchone()[0]
assert direct_week53_rows == late_week_rows

naive_weeks_in_2025 = con.execute(
    """
    SELECT COUNT(*)
    FROM dim_mmwr_week
    WHERE mmwr_year = '2025' AND TRY_CAST(mmwr_week AS INTEGER) <= 52
    """
).fetchone()[0]
assert naive_weeks_in_2025 == 52
naive_late_week_rows = con.execute(
    """
    SELECT COUNT(*)
    FROM fact_ili_weekly
    WHERE mmwr_year = '2025'
      AND TRY_CAST(mmwr_week AS INTEGER) > 52
      AND TRY_CAST(mmwr_week AS INTEGER) <= 52
    """
).fetchone()[0]
assert naive_late_week_rows == 0
assert weeks_in_2025 != naive_weeks_in_2025
assert late_week_rows != naive_late_week_rows
naive_calendar_join_rows = con.execute(
    """
    SELECT COUNT(*)
    FROM fact_ili_weekly
    WHERE mmwr_year = '2025' AND TRY_CAST(mmwr_week AS INTEGER) <= 52
    """
).fetchone()[0]
assert naive_calendar_join_rows == 225777
assert calendar_join_rows != naive_calendar_join_rows

findings = [
    {
        "defect_kind": "fixed_52_calendar_omission",
        "location": "dim_mmwr_week.mmwr_week",
        "magnitude": week53_calendar_rows,
        "expected_treatment": "Use the authoritative calendar and retain valid 2025 week 53 instead of hard-coding a 52-week year."
    },
    {
        "defect_kind": "dropped_ilinet_rows",
        "location": "fact_ili_weekly.mmwr_week",
        "magnitude": late_week_rows,
        "expected_treatment": "Include all ILINet rows joined to valid 2025 week 53 in annual rollups."
    }
]

answer = {
    "weeks_in_2025": weeks_in_2025,
    "late_week_rows": late_week_rows,
    "findings": findings
}
fingerprints = {
    "calendar_2025_valid_weeks": {
        "context": "weeks",
        "correct": weeks_in_2025,
        "naive": naive_weeks_in_2025,
        "tol": 0
    },
    "valid_week53_calendar_rows": {
        "context": "calendar rows",
        "correct": week53_calendar_rows,
        "naive": 0,
        "tol": 0
    },
    "week53_ilinet_observation_rows": {
        "context": "ILINet rows",
        "correct": late_week_rows,
        "naive": naive_late_week_rows,
        "tol": 0
    },
    "calendar_join_2025_rows": {
        "context": "2025 rows",
        "correct": calendar_join_rows,
        "naive": naive_calendar_join_rows,
        "tol": 0
    }
}
assert fingerprints["valid_week53_calendar_rows"]["correct"] == week53_calendar_rows == 1
assert fingerprints["valid_week53_calendar_rows"]["correct"] != fingerprints["valid_week53_calendar_rows"]["naive"]
print(json.dumps({"task_id": TASK_ID, "answer": answer, "cross_check": "agree:calendar-count-and-independent-fact-join", "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))
