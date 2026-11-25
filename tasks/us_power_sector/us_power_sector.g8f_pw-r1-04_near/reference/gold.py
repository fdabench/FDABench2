"""Runtime reconciliation of a FERC utility plant portfolio."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, duckdb
TASK_ID = "us_power_sector.g8f_pw-r1-04_near"
DB = f"{_DATA_ROOT}/us_power_sector/output/duckdb/us_power_sector.duckdb"
UTILITY = 303
YEAR = 2020

def compute():
    with duckdb.connect(DB, read_only=True) as con:
        con.execute("PRAGMA threads=1")
        all_history_rows = con.execute("SELECT count(*) FROM fact_ferc1_all_plants WHERE utility_id_ferc1 = ?", [UTILITY]).fetchone()[0]
        groups = con.execute("""
            SELECT plant_id_pudl, COUNT(*) AS n, MAX(capacity_mw) AS retained_capacity,
                   SUM(capacity_mw) AS raw_capacity, AVG(capacity_mw) AS average_capacity
            FROM fact_ferc1_all_plants
            WHERE utility_id_ferc1 = ? AND report_year = ?
            GROUP BY utility_id_ferc1, plant_id_pudl, report_year
        """, [UTILITY, YEAR]).fetchall()
    answer = {
        "reconciled_capacity_mw": round(sum(float(r[2] or 0) for r in groups), 3),
        "identity_year_count": len(groups),
        "duplicate_identity_years": sum(r[1] > 1 for r in groups),
        "raw_source_rows": sum(r[1] for r in groups),
        "raw_capacity_mw": round(sum(float(r[3] or 0) for r in groups), 3),
        "additional_source_rows": sum(r[1] - 1 for r in groups),
    }
    average = round(sum(float(r[4] or 0) for r in groups), 3)
    fingerprints = {
        "max_vs_raw": {"field": "reconciled_capacity_mw", "correct": answer["reconciled_capacity_mw"], "naive": answer["raw_capacity_mw"], "tol": 0.001, "context": "Sum every source record instead of retaining one capacity per identity"},
        "max_vs_average": {"field": "reconciled_capacity_mw", "correct": answer["reconciled_capacity_mw"], "naive": average, "tol": 0.001, "context": "Average repeated capacities rather than retaining the maximum"},
        "groups_vs_excess": {"field": "additional_source_rows", "correct": answer["additional_source_rows"], "naive": answer["duplicate_identity_years"], "tol": 0, "context": "Count duplicate groups instead of records beyond the first"},
        "year_scope": {"field": "raw_source_rows", "correct": answer["raw_source_rows"], "naive": int(all_history_rows), "tol": 0, "context": "Use the exact reporting-year slice"}
    }
    return {"task_id": TASK_ID, "answer": answer, "fingerprints": fingerprints}

if __name__ == "__main__":
    print(json.dumps(compute(), sort_keys=True, separators=(",", ":")))
