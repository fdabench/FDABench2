import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


DB_DIR = f"{_DATA_ROOT}/us_automotive_quality_supply_chain"
TASK_ID = "us_automotive_quality_supply_chain.14"


def main():
    os.chdir(DB_DIR)
    db_path = os.path.join(
        DB_DIR, "output/duckdb/us_automotive_quality_supply_chain.duckdb"
    )
    con = duckdb.connect(db_path, read_only=True)

    source_rows = con.execute(
        "SELECT COUNT(*) FROM fact_fuel_economy_vehicle"
    ).fetchone()[0]
    year_rows = dict(
        con.execute(
            """
            SELECT model_year, COUNT(*)
            FROM fact_fuel_economy_vehicle
            GROUP BY model_year
            ORDER BY model_year
            """
        ).fetchall()
    )
    flag_rows = con.execute(
        """
        SELECT COUNT(*)
        FROM fact_fuel_economy_vehicle
        WHERE lower(trim(coalesce(phev_blended, ''))) = 'true'
        """
    ).fetchone()[0]
    text_rows = con.execute(
        """
        SELECT COUNT(*)
        FROM fact_fuel_economy_vehicle
        WHERE lower(coalesce(fuel_type, '')) LIKE '%electricity%'
        """
    ).fetchone()[0]
    by_year = {
        row[0]: (row[1], row[2])
        for row in con.execute(
            """
            SELECT model_year,
                   COUNT(*) FILTER (
                       WHERE lower(trim(coalesce(phev_blended, ''))) = 'true'
                   ) AS flag_count,
                   COUNT(*) FILTER (
                       WHERE lower(coalesce(fuel_type, '')) LIKE '%electricity%'
                   ) AS text_count
            FROM fact_fuel_economy_vehicle
            GROUP BY model_year
            ORDER BY model_year
            """
        ).fetchall()
    }

    distinct_flag_rows = con.execute(
        """
        SELECT COUNT(*)
        FROM (
            SELECT DISTINCT fuel_vehicle_id
            FROM fact_fuel_economy_vehicle
            WHERE lower(trim(coalesce(phev_blended, ''))) = 'true'
        )
        """
    ).fetchone()[0]

    assert source_rows == 2500
    assert year_rows == {"2010": 573, "2011": 608, "2012": 635, "2013": 647, "2014": 37}
    assert flag_rows == 4
    assert distinct_flag_rows == flag_rows
    assert text_rows == 18
    assert by_year == {
        "2010": (0, 0),
        "2011": (0, 3),
        "2012": (1, 6),
        "2013": (3, 9),
        "2014": (0, 0),
    }

    disagreement_rows = text_rows - flag_rows
    assert disagreement_rows == 14
    assert disagreement_rows != 0

    naive_global = text_rows
    assert naive_global != flag_rows

    answer = {"blended_vehicle_count": int(flag_rows)}
    fingerprints = {
        "snapshot_rows": {
            "correct": int(source_rows),
            "naive": None,
            "tol": 0,
            "context": "fuel-economy rows",
        },
        "snapshot_years": {
            "correct": len(year_rows),
            "naive": None,
            "tol": 0,
            "context": "model years",
        },
        "source_cohort_rows": {
            "correct": int(flag_rows),
            "naive": int(naive_global),
            "tol": 0,
            "context": "blended vehicles",
        },
        "screening_cohort_rows": {
            "correct": int(text_rows),
            "naive": int(flag_rows),
            "tol": 0,
            "context": "electricity vehicles",
        },
        "cohort_reconciliation_rows": {
            "correct": int(disagreement_rows),
            "naive": 0,
            "tol": 0,
            "context": "fuel rows",
        },
        "year_2011_flag_rows": {
            "correct": int(by_year["2011"][0]),
            "naive": int(by_year["2011"][1]),
            "tol": 0,
            "context": "2011 vehicles",
        },
        "year_2012_flag_rows": {
            "correct": int(by_year["2012"][0]),
            "naive": int(by_year["2012"][1]),
            "tol": 0,
            "context": "2012 vehicles",
        },
        "year_2013_flag_rows": {
            "correct": int(by_year["2013"][0]),
            "naive": int(by_year["2013"][1]),
            "tol": 0,
            "context": "2013 vehicles",
        },
        "year_2014_flag_rows": {
            "correct": int(by_year["2014"][0]),
            "naive": None,
            "tol": 0,
            "context": "2014 vehicles",
        },
    }

    answer.update({'source_cohort_rows': int(flag_rows), 'screening_cohort_rows': int(text_rows), 'cohort_reconciliation_rows': int(disagreement_rows)})
    result = {
        "task_id": TASK_ID,
        "answer": answer,
        "cross_check": "agree:flag-filtered rows and distinct fuel_vehicle_id cohort",
        "fingerprints": fingerprints,
    }
    print(json.dumps(result, separators=(",", ":"), sort_keys=True))


if __name__ == "__main__":
    main()
