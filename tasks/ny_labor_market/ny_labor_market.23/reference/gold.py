import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


os.chdir(f"{_DATA_ROOT}/ny_labor_market")
con = duckdb.connect("output/duckdb/ny_labor_market.duckdb", read_only=True)

joined = con.execute(
    """
    SELECT
      COUNT(*) AS total_rows,
      COUNT(*) FILTER (WHERE x.qcew_industry_code IS NOT NULL) AS mapped_rows,
      COUNT(*) FILTER (WHERE x.qcew_industry_code IS NULL) AS unmapped_rows,
      COUNT(*) FILTER (WHERE d.seasonal = 'S') AS sa_rows,
      COUNT(*) FILTER (WHERE d.seasonal = 'U') AS nsa_rows
    FROM fact_ces_monthly_ny f
    JOIN dim_ces_series_ny d USING (series_id)
    LEFT JOIN xw_ces_industry_naics x
      ON d.industry_code = x.ces_industry_code
    """
).fetchone()
total_rows, mapped_rows, unmapped_rows, sa_rows, nsa_rows = map(int, joined)
assert mapped_rows + unmapped_rows == total_rows
assert sa_rows + nsa_rows == total_rows

pre_post_bridge_row_delta = int(
    con.execute(
        """
        SELECT COUNT(*) - (SELECT COUNT(*) FROM fact_ces_monthly_ny)
        FROM fact_ces_monthly_ny f
        JOIN dim_ces_series_ny d USING (series_id)
        LEFT JOIN xw_ces_industry_naics x
          ON d.industry_code = x.ces_industry_code
        """
    ).fetchone()[0]
)
assert pre_post_bridge_row_delta == 0
bridge_duplicate_code_rows = int(
    con.execute(
        """
        SELECT COUNT(*) - COUNT(DISTINCT ces_industry_code)
        FROM xw_ces_industry_naics
        """
    ).fetchone()[0]
)
assert bridge_duplicate_code_rows == 0

retained_percent = 100.0 * mapped_rows / total_rows

inner_join_rows = int(
    con.execute(
        """
        SELECT COUNT(*)
        FROM fact_ces_monthly_ny f
        JOIN dim_ces_series_ny d USING (series_id)
        JOIN xw_ces_industry_naics x
          ON d.industry_code = x.ces_industry_code
        WHERE x.qcew_industry_code IS NOT NULL
        """
    ).fetchone()[0]
)
assert inner_join_rows == mapped_rows
inner_join_percent = 100.0 * inner_join_rows / inner_join_rows
assert inner_join_percent != round(retained_percent, 4)

s_only = con.execute(
    """
    SELECT
      COUNT(*) AS total_rows,
      COUNT(*) FILTER (WHERE x.qcew_industry_code IS NOT NULL) AS mapped_rows,
      COUNT(*) FILTER (WHERE x.qcew_industry_code IS NULL) AS unmapped_rows
    FROM fact_ces_monthly_ny f
    JOIN dim_ces_series_ny d USING (series_id)
    LEFT JOIN xw_ces_industry_naics x
      ON d.industry_code = x.ces_industry_code
    WHERE d.seasonal = 'S'
    """
).fetchone()
s_total, s_mapped, s_unmapped = map(int, s_only)
s_only_percent = 100.0 * s_mapped / s_total
assert s_unmapped != unmapped_rows

fact_path = "output/datasets/employment_payroll/tables/bls_ces/fact_ces_monthly_ny.parquet"
dim_path = "output/datasets/employment_payroll/tables/bls_ces/dim_ces_series_ny.parquet"
direct = con.execute(
    f"""
    SELECT COUNT(*) AS total_rows,
           COUNT(*) FILTER (WHERE x.qcew_industry_code IS NOT NULL) AS mapped_rows,
           COUNT(*) FILTER (WHERE x.qcew_industry_code IS NULL) AS unmapped_rows
    FROM read_parquet('{fact_path}') f
    JOIN read_parquet('{dim_path}') d USING (series_id)
    LEFT JOIN xw_ces_industry_naics x
      ON d.industry_code = x.ces_industry_code
    """
).fetchone()
assert tuple(map(int, direct)) == (total_rows, mapped_rows, unmapped_rows)

answer = {
    "total_rows": total_rows,
    "mapped_rows": mapped_rows,
    "retained_percent": round(retained_percent, 4),
    "unmapped_rows": unmapped_rows,
}
fingerprints = {
    "total_ces_fact_rows": {
        "correct": total_rows,
        "naive": inner_join_rows,
        "tol": 0,
        "context": "fact rows",
    },
    "mapped_ces_fact_rows": {
        "correct": mapped_rows,
        "naive": None,
        "tol": 0,
        "context": "mapped rows",
    },
    "unmapped_ces_fact_rows": {
        "correct": unmapped_rows,
        "naive": s_unmapped,
        "tol": 0,
        "context": "unmapped rows",
    },
    "retained_bridge_percent": {
        "correct": round(retained_percent, 4),
        "naive": inner_join_percent,
        "tol": 0,
        "context": "retained percent",
    },
    "seasonally_adjusted_rows": {
        "correct": sa_rows,
        "naive": None,
        "tol": 0,
        "context": "seasonally adjusted rows",
    },
    "not_seasonally_adjusted_rows": {
        "correct": nsa_rows,
        "naive": None,
        "tol": 0,
        "context": "not seasonally adjusted rows",
    },
    "pre_post_bridge_row_delta": {
        "correct": pre_post_bridge_row_delta,
        "naive": -unmapped_rows,
        "tol": 0,
        "context": "row delta",
    },
    "bridge_duplicate_code_rows": {
        "correct": bridge_duplicate_code_rows,
        "naive": None,
        "tol": 0,
        "context": "duplicate codes",
    },
}

print(json.dumps({
    "task_id": "ny_labor_market.23",
    "answer": answer,
    "cross_check": "agree:DuckDB relation and direct CES parquet files",
    "fingerprints": fingerprints,
}, sort_keys=True, separators=(",", ":")))
