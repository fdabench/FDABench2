#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


os.chdir(f"{_DATA_ROOT}/ny_labor_market")
con = duckdb.connect("output/duckdb/ny_labor_market.duckdb", read_only=True)

KEY = """
    d.state_code = '36' AND d.area_code = '00000'
    AND d.industry_code = '00000000' AND d.data_type_code = '01'
"""

def pair(year, period):
    rows = con.execute(
        f"""
        SELECT d.seasonal, f.value
        FROM fact_ces_monthly_ny f
        JOIN dim_ces_series_ny d USING (series_id)
        WHERE {KEY} AND f.year = ? AND f.period = ?
        ORDER BY d.seasonal
        """, [year, period]).fetchall()
    assert [r[0] for r in rows] == ['S', 'U']
    vals = {r[0]: round(float(r[1]), 1) for r in rows}
    return vals

jan2024 = pair(2024, 'M01')
chosen = jan2024['S']
nsa = jan2024['U']
combined = round(chosen + nsa, 1)

assert chosen == 9796.3
assert nsa == 9614.2
assert combined == 19410.5
assert chosen != nsa
assert combined != chosen

suite_cases = [
    (2023, 'M01'), (2023, 'M07'),
    (2024, 'M01'), (2024, 'M07'),
    (2025, 'M01'), (2025, 'M07'),
]
suite_values = {f"{y}-{p}": pair(y, p) for y, p in suite_cases}
assert suite_values['2023-M01']['S'] == 9654.2
assert suite_values['2023-M07']['S'] == 9732.5
assert suite_values['2024-M07']['S'] == 9880.7
assert suite_values['2025-M01']['S'] == 9961.8
assert suite_values['2025-M07']['S'] == 9940.1

variant_rows = int(con.execute(
    f"""SELECT COUNT(*) FROM fact_ces_monthly_ny f
        JOIN dim_ces_series_ny d USING (series_id)
        WHERE {KEY} AND f.year BETWEEN 2022 AND 2025"""
).fetchone()[0])
logical_keys = int(con.execute(
    f"""SELECT COUNT(*) FROM (
        SELECT f.year, f.period
        FROM fact_ces_monthly_ny f JOIN dim_ces_series_ny d USING (series_id)
        WHERE {KEY} AND f.year BETWEEN 2022 AND 2025
        GROUP BY f.year, f.period
    )"""
).fetchone()[0])
assert variant_rows == 96
assert logical_keys == 48
assert variant_rows == logical_keys * 2

pivot = con.execute(
    f"""SELECT MAX(f.value) FILTER (WHERE d.seasonal='S'),
               MAX(f.value) FILTER (WHERE d.seasonal='U')
        FROM fact_ces_monthly_ny f JOIN dim_ces_series_ny d USING (series_id)
        WHERE {KEY} AND f.year=2024 AND f.period='M01'"""
).fetchone()
assert tuple(round(float(x), 1) for x in pivot) == (chosen, nsa)
assert round(sum(float(x) for x in pivot), 1) == combined

naive_convention = "Unadjusted view"
naive_value = nsa
naive_combined = chosen
assert naive_convention != "Adjusted view"
assert naive_value != chosen
assert naive_combined != combined

answer = {
    "chosen_value": chosen,
    "seasonal_convention": "Adjusted view",
    "combined_level": combined,
}
fingerprints = {
    "jan2024_sa_level": {"correct": chosen, "naive": nsa, "tol": 0.1, "context": "thousand jobs"},
    "jan2024_nsa_level": {"correct": nsa, "naive": None, "tol": 0.1, "context": "thousand jobs"},
    "jan2024_combined_level": {"correct": combined, "naive": naive_combined, "tol": 0.1, "context": "thousand jobs"},
    "variant_rows_2022_2025": {"correct": variant_rows, "naive": logical_keys, "tol": 0, "context": "CES variant rows"},
    "distinct_logical_keys_2022_2025": {"correct": logical_keys, "naive": variant_rows, "tol": 0, "context": "CES monthly keys"},
    "jan2023_sa_level": {"correct": suite_values['2023-M01']['S'], "naive": suite_values['2023-M01']['U'], "tol": 0.1, "context": "2023 thousand jobs"},
    "jul2023_sa_level": {"correct": suite_values['2023-M07']['S'], "naive": suite_values['2023-M07']['U'], "tol": 0.1, "context": "2023 thousand jobs"},
    "jul2024_sa_level": {"correct": suite_values['2024-M07']['S'], "naive": suite_values['2024-M07']['U'], "tol": 0.1, "context": "2024 thousand jobs"},
    "jan2025_sa_level": {"correct": suite_values['2025-M01']['S'], "naive": suite_values['2025-M01']['U'], "tol": 0.1, "context": "2025 thousand jobs"},
    "jul2025_sa_level": {"correct": suite_values['2025-M07']['S'], "naive": suite_values['2025-M07']['U'], "tol": 0.1, "context": "2025 thousand jobs"},
}

print(json.dumps({
    "task_id": "ny_labor_market.04",
    "answer": answer,
    "cross_check": "agree:S/U pivot and independent pair selection",
    "fingerprints": fingerprints,
}, sort_keys=True, separators=(",", ":")))
