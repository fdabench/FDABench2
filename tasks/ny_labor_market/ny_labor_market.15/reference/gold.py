#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


os.chdir(f"{_DATA_ROOT}/ny_labor_market")
con = duckdb.connect("output/duckdb/ny_labor_market.duckdb", read_only=True)


def levels(month):
    rows = con.execute(
        """
        SELECT d.seasonal, f.value
        FROM fact_jolts_state_monthly_ny AS f
        JOIN dim_jolts_series_ny AS d USING (series_id)
        WHERE f.report_month = ?
          AND d.state_code = '36'
          AND d.area_code = '00000'
          AND d.industry_code = '000000'
          AND d.sizeclass_code = '00'
          AND d.dataelement_code = 'LD'
          AND d.ratelevel_code = 'L'
        ORDER BY d.seasonal
        """,
        [month],
    ).fetchall()
    return {seasonal: float(value) for seasonal, value in rows}


target = levels("2024-01")
assert set(target) == {"S", "U"}
assert target["S"] == 96.0
assert target["U"] == 128.0
assert target["S"] != target["U"]
mixed_sum = target["S"] + target["U"]
assert mixed_sum == 224.0
assert mixed_sum != target["S"]

direct = dict(
    con.execute(
        """
        SELECT rtrim(series_id), value
        FROM fact_jolts_state_monthly_ny
        WHERE report_month = '2024-01'
          AND rtrim(series_id) IN ('JTS000000360000000LDL', 'JTU000000360000000LDL')
        ORDER BY rtrim(series_id)
        """
    ).fetchall()
)
assert direct["JTS000000360000000LDL"] == target["S"]
assert direct["JTU000000360000000LDL"] == target["U"]

suite_months = ("2021-01", "2021-06", "2022-01", "2023-01", "2024-01", "2024-06", "2025-01", "2025-12")
suite = {month: levels(month) for month in suite_months}
for month, vals in suite.items():
    assert set(vals) == {"S", "U"}
    assert vals["S"] != vals["U"]
assert suite == {
    "2021-01": {"S": 109.0, "U": 149.0},
    "2021-06": {"S": 56.0, "U": 52.0},
    "2022-01": {"S": 79.0, "U": 120.0},
    "2023-01": {"S": 111.0, "U": 140.0},
    "2024-01": {"S": 96.0, "U": 128.0},
    "2024-06": {"S": 79.0, "U": 73.0},
    "2025-01": {"S": 77.0, "U": 111.0},
    "2025-12": {"S": 127.0, "U": 142.0},
}

pair_rows = con.execute(
    """
    SELECT COUNT(*)
    FROM fact_jolts_state_monthly_ny AS f
    JOIN dim_jolts_series_ny AS d USING (series_id)
    WHERE f.report_month = '2024-01'
      AND d.state_code = '36' AND d.area_code = '00000'
      AND d.industry_code = '000000' AND d.sizeclass_code = '00'
      AND d.dataelement_code = 'LD' AND d.ratelevel_code = 'L'
    """
).fetchone()[0]
assert int(pair_rows) == 2

selected_rows = con.execute(
    """
    SELECT COUNT(*)
    FROM fact_jolts_state_monthly_ny AS f
    JOIN dim_jolts_series_ny AS d USING (series_id)
    WHERE f.report_month = '2024-01'
      AND d.seasonal = 'S'
      AND d.dataelement_code = 'LD' AND d.ratelevel_code = 'L'
    """
).fetchone()[0]
assert int(selected_rows) == 1

s_rows_2024 = con.execute(
    """
    SELECT COUNT(*)
    FROM fact_jolts_state_monthly_ny AS f
    JOIN dim_jolts_series_ny AS d USING (series_id)
    WHERE f.report_month LIKE '2024-%'
      AND d.state_code = '36' AND d.area_code = '00000'
      AND d.industry_code = '000000' AND d.sizeclass_code = '00'
      AND d.seasonal = 'S' AND d.dataelement_code = 'LD' AND d.ratelevel_code = 'L'
    """
).fetchone()[0]
u_rows_2024 = con.execute(
    """
    SELECT COUNT(*)
    FROM fact_jolts_state_monthly_ny AS f
    JOIN dim_jolts_series_ny AS d USING (series_id)
    WHERE f.report_month LIKE '2024-%'
      AND d.state_code = '36' AND d.area_code = '00000'
      AND d.industry_code = '000000' AND d.sizeclass_code = '00'
      AND d.seasonal = 'U' AND d.dataelement_code = 'LD' AND d.ratelevel_code = 'L'
    """
).fetchone()[0]
assert int(s_rows_2024) == 12
assert int(u_rows_2024) == 12

duplicate_rows = con.execute(
    """
    SELECT COUNT(*) - COUNT(DISTINCT f.series_id || ':' || f.report_month)
    FROM fact_jolts_state_monthly_ny AS f
    JOIN dim_jolts_series_ny AS d USING (series_id)
    WHERE f.report_month = '2024-01'
      AND d.state_code = '36' AND d.area_code = '00000'
      AND d.industry_code = '000000' AND d.sizeclass_code = '00'
      AND d.dataelement_code = 'LD' AND d.ratelevel_code = 'L'
    """
).fetchone()[0]
assert int(duplicate_rows) == 0

answer = {
    "headline_level": int(target["S"]),
    "variant": "Adjusted view",
    "unadjusted_level": int(target["U"]),
}
fingerprints = {
    "jan2024_ld_level_pair_rows": {
        "correct": int(pair_rows), "naive": 1, "tol": 0,
        "context": "JOLTS layoffs level rows",
    },
    "jan2024_selected_variant_rows": {
        "correct": int(selected_rows), "naive": int(pair_rows), "tol": 0,
        "context": "selected JOLTS series rows",
    },
    "jan2024_selected_level_thousand": {
        "correct": int(target["S"]), "naive": int(target["U"]), "tol": 0,
        "context": "thousand separations",
    },
    "jan2024_unadjusted_level_thousand": {
        "correct": int(target["U"]), "naive": int(target["S"]), "tol": 0,
        "context": "unadjusted thousand separations",
    },
    "jan2024_mixed_level_sum_thousand": {
        "correct": int(target["S"]), "naive": int(mixed_sum), "tol": 0,
        "context": "thousand separations",
    },
    "s_ld_level_rows_2024": {
        "correct": int(s_rows_2024), "naive": int(s_rows_2024 + u_rows_2024), "tol": 0,
        "context": "seasonally adjusted JOLTS rows",
    },
    "jan2024_ld_level_duplicate_rows": {
        "correct": int(duplicate_rows), "naive": None, "tol": 0,
        "context": "duplicate JOLTS rows",
    },
}
print(json.dumps({
    "task_id": "ny_labor_market.15",
    "answer": answer,
    "cross_check": "agree:dimension-join and direct-series lookup; S/U pair differs",
    "fingerprints": fingerprints,
}, sort_keys=True, separators=(",", ":")))
