import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


TASK_ID = "us_automotive_quality_supply_chain.27"
SCENARIO_ROOT = f"{_DATA_ROOT}/us_automotive_quality_supply_chain"
DB_PATH = os.path.join(
    SCENARIO_ROOT, "output/duckdb/us_automotive_quality_supply_chain.duckdb"
)


def main():
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect(database=DB_PATH, read_only=True)

    row_count = con.execute(
        "SELECT COUNT(*) FROM fact_fuel_economy_vehicle"
    ).fetchone()[0]

    vehicle_id_groups = con.execute(
        """
        SELECT COUNT(*)
        FROM (
          SELECT fuel_vehicle_id
          FROM fact_fuel_economy_vehicle
          GROUP BY fuel_vehicle_id
        )
        """
    ).fetchone()[0]
    represented_model_years = con.execute(
        "SELECT COUNT(DISTINCT model_year) FROM fact_fuel_economy_vehicle"
    ).fetchone()[0]
    fuel_document_rows = con.execute(
        """
        SELECT COUNT(*)
        FROM dim_source_document
        WHERE lower(local_path) LIKE 'output/documents/fueleconomy_download/%'
        """
    ).fetchone()[0]

    grouped_rows = con.execute(
        """
        SELECT COUNT(*)
        FROM (
          SELECT fuel_vehicle_id, COUNT(*) AS n
          FROM fact_fuel_economy_vehicle
          GROUP BY fuel_vehicle_id
        )
        """
    ).fetchone()[0]

    assert row_count == 2500
    assert vehicle_id_groups == row_count == 2500
    assert grouped_rows == row_count
    assert represented_model_years == 5
    assert fuel_document_rows == 6

    naive_year_answer = represented_model_years
    naive_document_answer = fuel_document_rows
    assert naive_year_answer != row_count
    assert naive_document_answer != row_count

    fingerprints = {
        "mounted_rows": {
            "correct": int(row_count),
            "naive": None,
            "tol": 0,
            "context": "rows",
        },
        "vehicle_id_groups": {
            "correct": int(vehicle_id_groups),
            "naive": None,
            "tol": 0,
            "context": "vehicles",
        },
        "grouped_rows_reconciled": {
            "correct": int(grouped_rows),
            "naive": None,
            "tol": 0,
            "context": "rows",
        },
        "represented_model_years": {
            "correct": int(represented_model_years),
            "naive": None,
            "tol": 0,
            "context": "years",
        },
        "fuel_document_rows": {
            "correct": int(fuel_document_rows),
            "naive": None,
            "tol": 0,
            "context": "documents",
        },
        "year_count_answer_trap": {
            "correct": int(row_count),
            "naive": int(naive_year_answer),
            "tol": 0,
            "context": "rows",
        },
        "document_count_answer_trap": {
            "correct": int(row_count),
            "naive": int(naive_document_answer),
            "tol": 0,
            "context": "rows",
        },
    }

    answer = {"row_count": int(row_count), "source_relation": "fact_fuel_economy_vehicle", "count_basis": "physical rows before filtering"}
    result = {
        "task_id": TASK_ID,
        "answer": answer,
        "cross_check": "agree:COUNT(*) and grouped fuel_vehicle_id population",
        "fingerprints": fingerprints,
    }
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
