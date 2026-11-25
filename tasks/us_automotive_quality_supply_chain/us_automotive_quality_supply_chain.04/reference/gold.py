import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import math
import os
from statistics import mean

import duckdb

DB = f"{_DATA_ROOT}/us_automotive_quality_supply_chain/output/duckdb/us_automotive_quality_supply_chain.duckdb"
os.chdir(f"{_DATA_ROOT}/us_automotive_quality_supply_chain")
con = duckdb.connect(DB, read_only=True)

row = con.execute("""
    SELECT COUNT(*) AS total_rows,
      COUNT(*) FILTER (WHERE TRY_CAST(range_miles AS DOUBLE) = 0) AS range_zero,
      COUNT(*) FILTER (WHERE TRY_CAST(range_miles AS DOUBLE) <> 0) AS range_available,
      AVG(TRY_CAST(range_miles AS DOUBLE)) FILTER (WHERE TRY_CAST(range_miles AS DOUBLE) <> 0) AS range_mean,
      AVG(TRY_CAST(range_miles AS DOUBLE)) AS range_naive,
      COUNT(*) FILTER (WHERE TRY_CAST(greenhouse_gas_score AS DOUBLE) = -1) AS ghg_minus_one,
      COUNT(*) FILTER (WHERE TRY_CAST(greenhouse_gas_score AS DOUBLE) <> -1) AS ghg_available,
      AVG(TRY_CAST(greenhouse_gas_score AS DOUBLE)) FILTER (WHERE TRY_CAST(greenhouse_gas_score AS DOUBLE) <> -1) AS ghg_mean,
      AVG(TRY_CAST(greenhouse_gas_score AS DOUBLE)) AS ghg_naive,
      COUNT(*) FILTER (WHERE TRY_CAST(battery_capacity_kwh AS DOUBLE) = 0) AS battery_zero,
      COUNT(*) FILTER (WHERE TRY_CAST(charge_time_240v AS DOUBLE) = 0) AS charge_zero,
      COUNT(DISTINCT fuel_vehicle_id) AS distinct_vehicle_ids
    FROM fact_fuel_economy_vehicle
""").fetchone()
(total_rows, range_zero, range_available, range_mean, range_naive,
 ghg_minus_one, ghg_available, ghg_mean, ghg_naive, battery_zero,
 charge_zero, distinct_vehicle_ids) = row

assert total_rows == 2500
assert range_zero == 2482
assert range_available == 18
assert ghg_minus_one == 1816
assert ghg_available == 684
assert battery_zero == 2493
assert charge_zero == 2482
assert distinct_vehicle_ids == total_rows
assert abs(range_mean - 263.22222222222223) < 1e-12
assert abs(ghg_mean - 5.454678362573099) < 1e-12
assert abs(range_naive - 1.8952) < 1e-12
assert abs(ghg_naive - 0.766) < 1e-12

rows = con.execute("""
    SELECT fuel_vehicle_id, range_miles, greenhouse_gas_score,
           battery_capacity_kwh, charge_time_240v
    FROM fact_fuel_economy_vehicle ORDER BY fuel_vehicle_id
""").fetchall()
assert len(rows) == total_rows
range_values = [float(r[1]) for r in rows]
ghg_values = [float(r[2]) for r in rows]
battery_values = [float(r[3]) for r in rows]
charge_values = [float(r[4]) for r in rows]
py_range_available = [v for v in range_values if v != 0]
py_ghg_available = [v for v in ghg_values if v != -1]
assert len(py_range_available) == range_available
assert len(py_ghg_available) == ghg_available
assert sum(v == 0 for v in range_values) == range_zero
assert sum(v == -1 for v in ghg_values) == ghg_minus_one
assert sum(v == 0 for v in battery_values) == battery_zero
assert sum(v == 0 for v in charge_values) == charge_zero
assert math.isclose(mean(py_range_available), range_mean, rel_tol=0, abs_tol=1e-12)
assert math.isclose(mean(py_ghg_available), ghg_mean, rel_tol=0, abs_tol=1e-12)

answer = {
    "range_mean_available": round(range_mean, 3),
    "ghg_mean_available": round(ghg_mean, 3),
    "range_unavailable_count": int(range_zero),
    "ghg_unavailable_count": int(ghg_minus_one),
}
fingerprints = {
    "snapshot_rows": {"correct": int(total_rows), "naive": None, "tol": 0, "context": "rows"},
    "range_unavailable_rows": {"correct": int(range_zero), "naive": 0, "tol": 0, "context": "range"},
    "range_available_rows": {"correct": int(range_available), "naive": int(total_rows), "tol": 0, "context": "range"},
    "range_mean_available": {"correct": round(range_mean, 3), "naive": round(range_naive, 3), "tol": 0.001, "context": "range"},
    "ghg_unavailable_rows": {"correct": int(ghg_minus_one), "naive": 0, "tol": 0, "context": "ghg"},
    "ghg_available_rows": {"correct": int(ghg_available), "naive": int(total_rows), "tol": 0, "context": "ghg"},
    "ghg_mean_available": {"correct": round(ghg_mean, 3), "naive": round(ghg_naive, 3), "tol": 0.001, "context": "ghg"},
    "battery_unavailable_rows": {"correct": int(battery_zero), "naive": 0, "tol": 0, "context": "battery"},
    "charge_unavailable_rows": {"correct": int(charge_zero), "naive": 0, "tol": 0, "context": "charge"},
    "distinct_vehicle_ids": {"correct": int(distinct_vehicle_ids), "naive": None, "tol": 0, "context": "vehicle"},
}

findings = [
    {"defect_kind": "zero_unavailable_sentinel", "location": "fact_fuel_economy_vehicle.range_miles", "magnitude": int(range_zero), "naive_mean": round(range_naive, 3), "available_mean": round(range_mean, 3)},
    {"defect_kind": "zero_unavailable_sentinel", "location": "fact_fuel_economy_vehicle.battery_capacity_kwh", "magnitude": int(battery_zero)},
    {"defect_kind": "zero_unavailable_sentinel", "location": "fact_fuel_economy_vehicle.charge_time_240v", "magnitude": int(charge_zero)},
    {"defect_kind": "negative_unavailable_sentinel", "location": "fact_fuel_economy_vehicle.greenhouse_gas_score", "magnitude": int(ghg_minus_one), "naive_mean": round(ghg_naive, 3), "available_mean": round(ghg_mean, 3)},
]
for f in findings:
    assert isinstance(f["magnitude"], int) and f["magnitude"] > 0

print(json.dumps({
    "task_id": "us_automotive_quality_supply_chain.04",
    "answer": answer,
    "cross_check": "agree:conditional SQL aggregates and ordered Python sentinel partitions",
    "fingerprints": fingerprints,
}, sort_keys=True, separators=(",", ":")))
