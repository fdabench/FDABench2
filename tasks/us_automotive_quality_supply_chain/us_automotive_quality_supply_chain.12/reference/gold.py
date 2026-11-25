import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


os.chdir(f"{_DATA_ROOT}/us_automotive_quality_supply_chain")


def run():
    con = duckdb.connect(
        "output/duckdb/us_automotive_quality_supply_chain.duckdb", read_only=True
    )

    total_rows = int(
        con.execute("SELECT count(*) FROM fact_recall_campaign").fetchone()[0]
    )
    type_v_rows = int(
        con.execute(
            """SELECT count(*) FROM fact_recall_campaign
               WHERE right(trim(recall_type), 1) = 'V'"""
        ).fetchone()[0]
    )
    unknown_year_rows = int(
        con.execute(
            """SELECT count(*) FROM fact_recall_campaign
               WHERE trim(model_year) = '9999'"""
        ).fetchone()[0]
    )
    in_scope_rows = int(
        con.execute(
            """SELECT count(*) FROM fact_recall_campaign
               WHERE right(trim(recall_type), 1) = 'V'
                 AND trim(model_year) <> '9999'"""
        ).fetchone()[0]
    )
    excluded_rows = total_rows - in_scope_rows
    type_non_vehicle_known = int(
        con.execute(
            """SELECT count(*) FROM fact_recall_campaign
               WHERE right(trim(recall_type), 1) <> 'V'
                 AND trim(model_year) <> '9999'"""
        ).fetchone()[0]
    )
    type_non_vehicle_rows = total_rows - type_v_rows
    vehicle_unknown_rows = int(
        con.execute(
            """SELECT count(*) FROM fact_recall_campaign
               WHERE right(trim(recall_type), 1) = 'V'
                 AND trim(model_year) = '9999'"""
        ).fetchone()[0]
    )
    assert total_rows == 221023
    assert type_v_rows == 216407
    assert type_non_vehicle_rows == 4616
    assert unknown_year_rows == 3450
    assert type_non_vehicle_known == 1171
    assert vehicle_unknown_rows == 5
    assert in_scope_rows == 216402
    assert excluded_rows == 4621
    assert in_scope_rows + excluded_rows == total_rows

    rows = con.execute(
        "SELECT recall_type, model_year FROM fact_recall_campaign ORDER BY recall_row_id"
    ).fetchall()
    py_in_scope = sum(
        1
        for recall_type, model_year in rows
        if str(recall_type or "").strip().endswith("V")
        and str(model_year or "").strip() != "9999"
    )
    assert len(rows) == total_rows
    assert py_in_scope == in_scope_rows

    cohort_rows = {}
    for prefix in ("20", "21", "22", "23", "24", "25"):
        row = con.execute(
            """SELECT count(*),
                      sum(CASE WHEN right(trim(recall_type), 1) = 'V'
                                 AND trim(model_year) <> '9999' THEN 1 ELSE 0 END),
                      sum(CASE WHEN right(trim(recall_type), 1) <> 'V'
                                  OR trim(model_year) = '9999' THEN 1 ELSE 0 END),
                      sum(CASE WHEN right(trim(recall_type), 1) = 'V' THEN 1 ELSE 0 END),
                      sum(CASE WHEN trim(model_year) = '9999' THEN 1 ELSE 0 END)
               FROM fact_recall_campaign
               WHERE substr(nhtsa_campaign_number, 1, 2) = ?""",
            [prefix],
        ).fetchone()
        cohort_rows[prefix] = tuple(int(x) for x in row)
    model_year_rows = {}
    for year in ("2019", "2020", "2024", "2025", "9999"):
        row = con.execute(
            """SELECT count(*),
                      sum(CASE WHEN right(trim(recall_type), 1) = 'V'
                                 AND trim(model_year) <> '9999' THEN 1 ELSE 0 END),
                      sum(CASE WHEN right(trim(recall_type), 1) <> 'V'
                                  OR trim(model_year) = '9999' THEN 1 ELSE 0 END),
                      sum(CASE WHEN right(trim(recall_type), 1) = 'V' THEN 1 ELSE 0 END),
                      sum(CASE WHEN trim(model_year) = '9999' THEN 1 ELSE 0 END)
               FROM fact_recall_campaign WHERE model_year = ?""",
            [year],
        ).fetchone()
        model_year_rows[year] = tuple(int(x) for x in row)
    assert cohort_rows["20"] == (50383, 49611, 772, 49614, 427)
    assert cohort_rows["25"] == (4739, 4669, 70, 4669, 70)
    assert model_year_rows["2019"] == (23103, 23051, 52, 23051, 0)
    assert model_year_rows["2024"] == (10606, 10589, 17, 10589, 0)

    naive_type_only = type_v_rows
    naive_all_rows = total_rows
    naive_exclusion_sum = type_non_vehicle_rows + unknown_year_rows
    assert naive_type_only != in_scope_rows
    assert naive_all_rows != in_scope_rows
    assert naive_exclusion_sum != excluded_rows

    duplicate_recall_ids = int(
        con.execute(
            """SELECT count(*) - count(DISTINCT recall_row_id)
               FROM fact_recall_campaign"""
        ).fetchone()[0]
    )
    assert duplicate_recall_ids == 0

    fingerprints = {
        "archive_recall_rows": {
            "correct": total_rows,
            "naive": None,
            "tol": 0,
            "context": "recall rows",
        },
        "vehicle_type_rows": {
            "correct": type_v_rows,
            "naive": total_rows,
            "tol": 0,
            "context": "vehicle recall rows",
        },
        "unknown_model_year_rows": {
            "correct": unknown_year_rows,
            "naive": None,
            "tol": 0,
            "context": "unknown model-year rows",
        },
        "vehicle_known_year_rows": {
            "correct": in_scope_rows,
            "naive": naive_type_only,
            "tol": 0,
            "context": "known-year vehicle recall rows",
        },
        "excluded_recall_rows": {
            "correct": excluded_rows,
            "naive": naive_exclusion_sum,
            "tol": 0,
            "context": "excluded recall rows",
        },
        "non_vehicle_recall_rows": {
            "correct": type_non_vehicle_rows,
            "naive": total_rows,
            "tol": 0,
            "context": "non-vehicle recall rows",
        },
        "duplicate_recall_row_ids": {
            "correct": duplicate_recall_ids,
            "naive": None,
            "tol": 0,
            "context": "duplicate recall row ids",
        },
        "cohort_2020_vehicle_rows": {
            "correct": cohort_rows["20"][1],
            "naive": cohort_rows["20"][3],
            "tol": 0,
            "context": "2020 vehicle recall rows",
        },
        "cohort_2025_vehicle_rows": {
            "correct": cohort_rows["25"][1],
            "naive": cohort_rows["25"][0],
            "tol": 0,
            "context": "2025 vehicle recall rows",
        },
        "model_year_2019_vehicle_rows": {
            "correct": model_year_rows["2019"][1],
            "naive": model_year_rows["2019"][0],
            "tol": 0,
            "context": "2019 vehicle recall rows",
        },
        "model_year_2024_vehicle_rows": {
            "correct": model_year_rows["2024"][1],
            "naive": model_year_rows["2024"][0],
            "tol": 0,
            "context": "2024 vehicle recall rows",
        },
    }
    for fp in fingerprints.values():
        if fp["naive"] is not None:
            assert abs(fp["correct"] - fp["naive"]) > fp["tol"]

    return {
        "task_id": "us_automotive_quality_supply_chain.12",
        "answer": {
            "in_scope_rows": in_scope_rows,
            "excluded_rows": excluded_rows,
            "cohort_2020_vehicle_rows": cohort_rows["20"][1],
            "cohort_2025_vehicle_rows": cohort_rows["25"][1],
        },
        "cross_check": "agree:SQL suffix/year predicates and independent Python row scan",
        "fingerprints": fingerprints,
    }


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, separators=(",", ":")))
