import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb

TASK_ID = "ny_labor_market.12"
SCENARIO = f"{_DATA_ROOT}/ny_labor_market"
os.chdir(SCENARIO)

con = duckdb.connect("output/duckdb/ny_labor_market.duckdb", read_only=True)
con.execute("set disabled_optimizers='statistics_propagation'")

row_sql = """
    SELECT
      AREATYPE, AREA, YEAR, QUARTER, NAICS, Owner,
      TRY_CAST(MNTH1EMP AS BIGINT) AS month1,
      TRY_CAST(MNTH2EMP AS BIGINT) AS month2,
      TRY_CAST(MNTH3EMP AS BIGINT) AS month3
    FROM fact_nys_qcew_quarterly
    WHERE AREATYPE = 'State'
      AND AREA = 'New York State'
      AND NAICS = '00'
      AND Owner = 'Total Private and Government'
      AND YEAR = 2020
      AND QUARTER = '2'
    ORDER BY AREATYPE, AREA, YEAR, QUARTER, NAICS, Owner
"""
rows = con.execute(row_sql).fetchall()
assert len(rows) == 1, f"expected one statewide Q2 2020 row, got {len(rows)}"
_, _, year, quarter, naics, owner, month1, month2, month3 = rows[0]
assert (year, quarter, naics, owner) == (2020, "2", "00", "Total Private and Government")
assert all(isinstance(v, int) for v in (month1, month2, month3))
assert (month1, month2, month3) == (7643358, 7860821, 8144688)

quarter_mean = (month1 + month2 + month3) / 3.0
naive_answer = int(round(quarter_mean))
assert quarter_mean == 7882955.666666667
assert month1 != naive_answer, "the documented arithmetic-mean trap must differ"

parquet_sql = """
    SELECT TRY_CAST(MNTH1EMP AS BIGINT), TRY_CAST(MNTH2EMP AS BIGINT), TRY_CAST(MNTH3EMP AS BIGINT)
    FROM read_parquet('output/datasets/wages/tables/nys_dol_qcew/year=2020/fact_nys_qcew_quarterly.parquet')
    WHERE AREATYPE = 'State' AND AREA = 'New York State' AND NAICS = '00'
      AND Owner = 'Total Private and Government' AND YEAR = 2020 AND QUARTER = '2'
    ORDER BY AREATYPE, AREA, YEAR, QUARTER, NAICS, Owner
"""
parquet_rows = con.execute(parquet_sql).fetchall()
assert len(parquet_rows) == 1
assert tuple(parquet_rows[0]) == (month1, month2, month3)

federal_rows = con.execute("""
    SELECT TRY_CAST(month1_emplvl AS BIGINT)
    FROM fact_qcew_quarterly_ny
    WHERE area_fips = '36000' AND own_code = '0' AND industry_code = '10'
      AND year = 2020 AND qtr = '2'
    ORDER BY area_fips, own_code, industry_code, year, qtr
""").fetchall()
assert len(federal_rows) == 1
federal_month1 = federal_rows[0][0]
assert isinstance(federal_month1, int)
source_delta = month1 - federal_month1
assert source_delta == 4251

answer = {
    "quarterly_employment": month1,
    "timing_reference": "first_month_pay_period_containing_12th",
}

fingerprints = {
    "state_q2_row_count": {"correct": len(rows), "naive": None, "tol": 0, "context": "rows"},
    "month1_pay_period_workers": {"correct": month1, "naive": None, "tol": 0, "context": "workers"},
    "month2_pay_period_workers": {"correct": month2, "naive": None, "tol": 0, "context": "workers"},
    "month3_pay_period_workers": {"correct": month3, "naive": None, "tol": 0, "context": "workers"},
    "timing_selected_workers": {"correct": month1, "naive": quarter_mean, "tol": 0.0, "context": "workers"},
    "timing_selected_workers_rounded": {"correct": month1, "naive": naive_answer, "tol": 0, "context": "workers"},
    "nys_federal_month1_delta_workers": {"correct": source_delta, "naive": None, "tol": 0, "context": "delta workers"},
}
assert abs(fingerprints["timing_selected_workers"]["correct"] - fingerprints["timing_selected_workers"]["naive"]) > fingerprints["timing_selected_workers"]["tol"]
assert fingerprints["timing_selected_workers_rounded"]["correct"] != fingerprints["timing_selected_workers_rounded"]["naive"]

print(json.dumps({
    "task_id": TASK_ID,
    "answer": answer,
    "cross_check": "agree:NYS table and year-partitioned parquet; federal comparison delta retained",
    "fingerprints": fingerprints,
}, sort_keys=True, separators=(",", ":")))
