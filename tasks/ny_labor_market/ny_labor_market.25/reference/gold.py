#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

os.chdir(f"{_DATA_ROOT}/ny_labor_market")
con = duckdb.connect("output/duckdb/ny_labor_market.duckdb", read_only=True)

row_count = int(con.execute("SELECT COUNT(*) FROM fact_nys_qcew_quarterly").fetchone()[0])
assert row_count == 18324052

joined_rows = int(con.execute("""
    SELECT COUNT(*)
    FROM fact_nys_qcew_quarterly f
    JOIN dim_naics d ON f.NAICS = d.naics_code
""").fetchone()[0])
assert joined_rows == row_count

naive_title_rows = int(con.execute("""
    SELECT COUNT(*)
    FROM fact_nys_qcew_quarterly f
    JOIN dim_naics d ON f.NAICS_TITLE = d.naics_title
""").fetchone()[0])
assert naive_title_rows == 0
assert naive_title_rows != joined_rows

full_key_count = int(con.execute("""
    SELECT COUNT(DISTINCT AREATYPE || '|' || AREA || '|' || CAST(YEAR AS VARCHAR) ||
                  '|' || QUARTER || '|' || NAICS || '|' || Owner)
    FROM fact_nys_qcew_quarterly
""").fetchone()[0])
omitted_areatype_count = int(con.execute("""
    SELECT COUNT(DISTINCT AREA || '|' || CAST(YEAR AS VARCHAR) || '|' || QUARTER ||
                  '|' || NAICS || '|' || Owner)
    FROM fact_nys_qcew_quarterly
""").fetchone()[0])
assert full_key_count == row_count
assert omitted_areatype_count == 17900914
assert omitted_areatype_count != full_key_count

missing_labels = int(con.execute("""
    SELECT COUNT(*)
    FROM fact_nys_qcew_quarterly f
    LEFT JOIN dim_naics d ON f.NAICS = d.naics_code
    WHERE d.naics_code IS NULL
""").fetchone()[0])
assert missing_labels == 0

year_counts = {int(y): int(n) for y, n in con.execute(
    "SELECT YEAR, COUNT(*) FROM fact_nys_qcew_quarterly GROUP BY YEAR"
).fetchall()}
assert year_counts[2024] == 765948
assert year_counts[2025] == 571661

area_counts = {str(a): int(n) for a, n in con.execute(
    "SELECT AREATYPE, COUNT(*) FROM fact_nys_qcew_quarterly GROUP BY AREATYPE"
).fetchall()}
assert area_counts["County"] == 8717208
assert area_counts["State"] == 479482

label_00 = con.execute("SELECT naics_title FROM dim_naics WHERE naics_code='00'").fetchone()[0]
label_11 = con.execute("SELECT naics_title FROM dim_naics WHERE naics_code='11'").fetchone()[0]
assert label_00 == "Total, All Industries"
assert label_11 == "Agriculture, Forestry, Fishing & Hunting"

source_wages = float(con.execute("SELECT SUM(CAST(TOTWAGE AS DOUBLE)) FROM fact_nys_qcew_quarterly").fetchone()[0])
enriched_wages = float(con.execute("""
    SELECT SUM(CAST(f.TOTWAGE AS DOUBLE))
    FROM fact_nys_qcew_quarterly f JOIN dim_naics d ON f.NAICS=d.naics_code
""").fetchone()[0])
assert abs(source_wages - enriched_wages) < 0.5

answer = {"row_count": row_count, "regression_status": "pass"}
fingerprints = {
    "source_rows": {"correct": row_count, "naive": None, "tol": 0, "context": "rows"},
    "numeric_code_join_rows": {"correct": joined_rows, "naive": naive_title_rows, "tol": 0, "context": "labeled rows"},
    "full_grain_distinct_rows": {"correct": full_key_count, "naive": omitted_areatype_count, "tol": 0, "context": "distinct rows"},
    "omitted_areatype_rows": {"correct": row_count, "naive": omitted_areatype_count, "tol": 0, "context": "area-definition rows"},
    "missing_industry_labels": {"correct": missing_labels, "naive": row_count - naive_title_rows, "tol": 0, "context": "missing labels"},
    "rows_2024": {"correct": year_counts[2024], "naive": None, "tol": 0, "context": "2024 rows"},
    "rows_2025": {"correct": year_counts[2025], "naive": None, "tol": 0, "context": "2025 rows"},
    "county_rows": {"correct": area_counts["County"], "naive": None, "tol": 0, "context": "County rows"},
    "state_rows": {"correct": area_counts["State"], "naive": None, "tol": 0, "context": "State rows"},
    "wage_sum_preserved": {"correct": round(source_wages, 2), "naive": None, "tol": 0.01, "context": "wage sum"},
}

print(json.dumps({"task_id": "ny_labor_market.25", "answer": answer,
                  "cross_check": "agree:numeric NAICS join and independent full-grain/wage conservation checks",
                  "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))
