#!/usr/bin/env python3
"""Runtime utility-year reconciliation using the exposure routine on a new slice."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb

TASK_ID = "us_power_sector.g8f_pw-r1-04_generalized"
DB = f"{_DATA_ROOT}/us_power_sector/output/duckdb/us_power_sector.duckdb"
UTILITY = 286
YEAR = 2024


def compute():
    with duckdb.connect(DB, read_only=True) as con:
        con.execute("PRAGMA threads=1")
        row = con.execute(
            """
            WITH g AS (
                SELECT utility_id_ferc1, plant_id_pudl, report_year, capacity_mw
                FROM fact_ferc1_all_plants
                WHERE utility_id_ferc1 = ? AND report_year = ?
            ), i AS (
                SELECT utility_id_ferc1, plant_id_pudl, report_year, COUNT(*) AS n,
                       MAX(capacity_mw) AS retained_capacity,
                       SUM(capacity_mw) AS raw_capacity
                FROM g
                GROUP BY utility_id_ferc1, plant_id_pudl, report_year
            )
            SELECT (SELECT COUNT(*) FROM g),
                   COUNT(*) FILTER (WHERE n > 1),
                   COALESCE(SUM(raw_capacity), 0),
                   COALESCE(SUM(retained_capacity), 0),
                   COALESCE(SUM(raw_capacity), 0) - COALESCE(SUM(retained_capacity), 0),
                   COUNT(*)
            FROM i
            """, [UTILITY, YEAR]).fetchone()
    rows, duplicate_groups, raw_capacity, capacity, overstatement, identities = row
    answer = {
        "source_row_count": int(rows),
        "identity_year_count": int(identities),
        "records_requiring_review": int(duplicate_groups),
        "raw_capacity_mw": round(float(raw_capacity), 3),
        "capacity_mw": round(float(capacity), 3),
        "capacity_difference_mw": round(float(overstatement), 3),
        "release_verdict": "Needs review" if int(duplicate_groups) else "Ready for release",
    }
    fingerprints = {
        "capacity_mw": {"correct": answer["capacity_mw"], "naive": answer["raw_capacity_mw"], "tol": 0.001, "context": "MW"},
        "capacity_difference_mw": {"correct": answer["capacity_difference_mw"], "naive": 0.0, "tol": 0.001, "context": "MW"},
        "records_requiring_review": {"correct": answer["records_requiring_review"], "naive": 0, "tol": 0, "context": "identity-year groups"},
        "raw_capacity_mw": {"correct": answer["raw_capacity_mw"], "naive": answer["capacity_mw"], "tol": 0.001, "context": "MW"},
        "release_verdict": {"correct": answer["release_verdict"], "naive": "Ready for release", "tol": 0, "context": "release"},
    }
    return {"task_id": TASK_ID, "answer": answer, "fingerprints": fingerprints}

if __name__ == "__main__":
    print(json.dumps(compute(), sort_keys=True, separators=(",", ":")))
