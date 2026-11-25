#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb


TASK_ID = "us_automotive_quality_supply_chain.05"
DATA_DIR = f"{_DATA_ROOT}/us_automotive_quality_supply_chain"
DB_PATH = os.path.join(DATA_DIR, "output/duckdb/us_automotive_quality_supply_chain.duckdb")


def main():
    os.chdir(DATA_DIR)
    con = duckdb.connect(DB_PATH, read_only=True)
    rows = con.execute(
        """
        SELECT vehicle_id, model_year, overall_rating
        FROM fact_safety_rating
        ORDER BY TRY_CAST(model_year AS INTEGER), vehicle_id
        """
    ).fetchall()
    total_rows = len(rows)
    distinct_variant_ids = con.execute(
        "SELECT COUNT(DISTINCT vehicle_id) FROM fact_safety_rating"
    ).fetchone()[0]
    distinct_model_year_groups = con.execute(
        "SELECT COUNT(DISTINCT (UPPER(make), UPPER(model), model_year)) FROM fact_safety_rating"
    ).fetchone()[0]
    numeric_rows = con.execute(
        "SELECT COUNT(*) FROM fact_safety_rating WHERE TRY_CAST(overall_rating AS DOUBLE) IS NOT NULL"
    ).fetchone()[0]
    unscored_rows = con.execute(
        "SELECT COUNT(*) FROM fact_safety_rating WHERE TRY_CAST(overall_rating AS DOUBLE) IS NULL"
    ).fetchone()[0]
    sql_avg = con.execute(
        "SELECT AVG(TRY_CAST(overall_rating AS DOUBLE)) FROM fact_safety_rating"
    ).fetchone()[0]
    sql_zero_avg = con.execute(
        "SELECT AVG(COALESCE(TRY_CAST(overall_rating AS DOUBLE), 0.0)) FROM fact_safety_rating"
    ).fetchone()[0]
    year_rows = con.execute(
        """
        SELECT model_year,
               COUNT(*) AS n,
               COUNT(*) FILTER (WHERE TRY_CAST(overall_rating AS DOUBLE) IS NOT NULL) AS numeric_n,
               COUNT(*) FILTER (WHERE TRY_CAST(overall_rating AS DOUBLE) IS NULL) AS unscored_n,
               AVG(TRY_CAST(overall_rating AS DOUBLE)) AS numeric_avg,
               AVG(COALESCE(TRY_CAST(overall_rating AS DOUBLE), 0.0)) AS zero_avg
        FROM fact_safety_rating
        GROUP BY model_year
        ORDER BY TRY_CAST(model_year AS INTEGER)
        """
    ).fetchall()

    parsed = []
    for vehicle_id, model_year, rating in rows:
        try:
            parsed.append(float(rating))
        except (TypeError, ValueError):
            pass
    py_avg = sum(parsed) / len(parsed)
    py_unscored = total_rows - len(parsed)

    assert total_rows == 17
    assert distinct_variant_ids == 17
    assert distinct_model_year_groups == 9
    assert numeric_rows == 13
    assert unscored_rows == 4
    assert len(parsed) == numeric_rows
    assert py_unscored == unscored_rows
    assert abs(py_avg - sql_avg) < 1e-12
    assert abs(sql_avg - sql_zero_avg) > 1.0
    assert abs(round(sql_avg, 3) - round(sql_zero_avg, 3)) > 0.1
    assert len(year_rows) == 2
    assert year_rows[0][0] == "2023" and year_rows[1][0] == "2024"
    assert year_rows[0][1:] == (2, 1, 1, 5.0, 2.5)
    assert year_rows[1][1] == 15 and year_rows[1][2:] == (12, 3, 4.916666666666667, 3.933333333333333)

    answer = {
        "average_rating": round(float(sql_avg), 3),
        "unscored_variants": int(unscored_rows),
        "safety_rows": int(total_rows),
        "numeric_rows": int(numeric_rows),
    }
    fingerprints = {
        "safety_rows": {"correct": int(total_rows), "naive": None, "tol": 0, "context": "rows"},
        "distinct_variant_ids": {"correct": int(distinct_variant_ids), "naive": int(distinct_model_year_groups), "tol": 0, "context": "variant ids"},
        "numeric_rows": {"correct": int(numeric_rows), "naive": int(total_rows), "tol": 0, "context": "rows"},
        "unscored_variants": {"correct": int(unscored_rows), "naive": 0, "tol": 0, "context": "variants"},
        "average_rating": {"correct": round(float(sql_avg), 3), "naive": round(float(sql_zero_avg), 3), "tol": 0.001, "context": "rating points"},
        "2024_numeric_rows": {"correct": int(year_rows[1][2]), "naive": int(year_rows[1][1]), "tol": 0, "context": "rows"},
        "2024_average_rating": {"correct": round(float(year_rows[1][4]), 3), "naive": round(float(year_rows[1][5]), 3), "tol": 0.001, "context": "rating points"},
    }
    for ref, fp in fingerprints.items():
        assert fp["naive"] is None or abs(float(fp["correct"]) - float(fp["naive"])) > fp["tol"]
    out = {
        "task_id": TASK_ID,
        "answer": answer,
        "cross_check": "agree:SQL TRY_CAST aggregate and independent row-wise numeric filter; 2023/2024 slices",
        "fingerprints": fingerprints,
    }
    print(json.dumps(out, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
