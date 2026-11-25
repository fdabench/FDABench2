import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
from decimal import Decimal, ROUND_HALF_UP

import duckdb


TASK_ID = "us_automotive_quality_supply_chain.26"
SCENARIO_ROOT = f"{_DATA_ROOT}/us_automotive_quality_supply_chain"
DB_PATH = os.path.join(SCENARIO_ROOT, "output/duckdb/us_automotive_quality_supply_chain.duckdb")


def main():
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect(database=DB_PATH, read_only=True)

    blended_vehicle_count, ghg_available_rows, ghg_unavailable_rows = con.execute(
        """
        SELECT
          COUNT(*) AS blended_vehicle_count,
          SUM(CASE WHEN TRY_CAST(greenhouse_gas_score AS INTEGER) <> -1 THEN 1 ELSE 0 END) AS ghg_available_rows,
          SUM(CASE WHEN TRY_CAST(greenhouse_gas_score AS INTEGER) = -1 THEN 1 ELSE 0 END) AS ghg_unavailable_rows
        FROM fact_fuel_economy_vehicle
        WHERE LOWER(TRIM(phev_blended)) = 'true'
        """
    ).fetchone()
    ghg_available_fraction_raw = ghg_available_rows / blended_vehicle_count
    ghg_available_fraction = float(
        Decimal(str(ghg_available_fraction_raw)).quantize(
            Decimal("0.0001"), rounding=ROUND_HALF_UP
        )
    )

    rows = con.execute(
        """
        SELECT phev_blended, greenhouse_gas_score
        FROM fact_fuel_economy_vehicle
        ORDER BY fuel_vehicle_id
        """
    ).fetchall()
    py_blended = [r for r in rows if str(r[0]).strip().lower() == "true"]
    py_available = [r for r in py_blended if int(str(r[1]).strip()) != -1]
    assert len(py_blended) == blended_vehicle_count
    assert len(py_available) == ghg_available_rows
    assert len(py_blended) - len(py_available) == ghg_unavailable_rows

    naive_rows = con.execute(
        """
        SELECT greenhouse_gas_score
        FROM fact_fuel_economy_vehicle
        WHERE LOWER(COALESCE(fuel_type, '')) LIKE '%electric%'
           OR LOWER(COALESCE(fuel_type_1, '')) LIKE '%electric%'
           OR LOWER(COALESCE(fuel_type_2, '')) LIKE '%electric%'
           OR LOWER(COALESCE(fuel_type, '')) LIKE '%plug%'
        ORDER BY fuel_vehicle_id
        """
    ).fetchall()
    naive_vehicle_count = len(naive_rows)
    naive_available_rows = sum(1 for (v,) in naive_rows if int(str(v).strip()) != -1)
    naive_fraction_raw = naive_available_rows / naive_vehicle_count
    naive_fraction = float(
        Decimal(str(naive_fraction_raw)).quantize(
            Decimal("0.0001"), rounding=ROUND_HALF_UP
        )
    )
    naive_sentinel_fraction = 1.0
    assert blended_vehicle_count == 4
    assert ghg_available_rows == 3
    assert ghg_unavailable_rows == 1
    assert ghg_available_fraction == 0.75
    assert naive_vehicle_count == 18
    assert naive_available_rows == 9
    assert naive_fraction == 0.5
    assert naive_sentinel_fraction != ghg_available_fraction
    assert naive_vehicle_count != blended_vehicle_count
    assert naive_fraction != ghg_available_fraction

    fingerprints = {
        "blended_rows": {"correct": blended_vehicle_count, "naive": naive_vehicle_count, "tol": 0, "context": "vehicles"},
        "ghg_available_rows": {"correct": ghg_available_rows, "naive": naive_available_rows, "tol": 0, "context": "scores"},
        "ghg_unavailable_rows": {"correct": ghg_unavailable_rows, "naive": None, "tol": 0, "context": "scores"},
        "ghg_available_fraction": {"correct": ghg_available_fraction_raw, "naive": naive_fraction_raw, "tol": 1e-9, "context": "fraction"},
        "ghg_sentinel_as_published_fraction": {"correct": ghg_available_fraction_raw, "naive": naive_sentinel_fraction, "tol": 1e-9, "context": "fraction"},
        "blended_denominator": {"correct": blended_vehicle_count, "naive": naive_vehicle_count, "tol": 0, "context": "denominator"},
    }

    answer = {
        "blended_vehicle_count": blended_vehicle_count,
        "ghg_available_fraction": ghg_available_fraction,
        "ghg_available_count": ghg_available_rows,
        "ghg_unavailable_count": ghg_unavailable_rows,
    }
    out = {
        "task_id": TASK_ID,
        "answer": answer,
        "cross_check": "agree:SQL explicit-flag counts and independent Python row scan",
        "fingerprints": fingerprints,
    }
    print(json.dumps(out, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
