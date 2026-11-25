import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import csv
import json
import os
__TASKDIR__ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
from pathlib import Path

import duckdb


TASK_DIR = Path(__TASKDIR__)
DATA_DIR = f"{_DATA_ROOT}/us_automotive_quality_supply_chain"
DB_PATH = DATA_DIR + "/output/duckdb/us_automotive_quality_supply_chain.duckdb"


def main():
    os.chdir(DATA_DIR)
    con = duckdb.connect(DB_PATH, read_only=True)

    source_rows = con.execute(
        "SELECT COUNT(*) FROM fact_manufacturer_communication"
    ).fetchone()[0]
    multi_rows = con.execute(
        """SELECT COUNT(*)
           FROM fact_manufacturer_communication
           WHERE model_year LIKE '%,%'"""
    ).fetchone()[0]

    rows = con.execute(
        """SELECT communication_row_id,
                  CAST(TRIM(tok) AS INTEGER) AS model_year,
                  TRY_CAST(nhtsa_id_number AS BIGINT) AS source_row_key
           FROM fact_manufacturer_communication
           CROSS JOIN UNNEST(string_split(model_year, ',')) AS u(tok)
           ORDER BY communication_row_id, model_year"""
    ).fetchall()
    applicability_rows = len(rows)
    distinct_pairs = con.execute(
        """SELECT COUNT(*)
           FROM (
             SELECT DISTINCT communication_row_id,
                    CAST(TRIM(tok) AS INTEGER) AS model_year
             FROM fact_manufacturer_communication
             CROSS JOIN UNNEST(string_split(model_year, ',')) AS u(tok)
           )"""
    ).fetchone()[0]
    year_2024_rows = con.execute(
        """SELECT COUNT(*)
           FROM fact_manufacturer_communication
           CROSS JOIN UNNEST(string_split(model_year, ',')) AS u(tok)
           WHERE TRIM(tok) = '2024'"""
    ).fetchone()[0]

    assert source_rows == 6000
    assert multi_rows == 2236
    assert applicability_rows == 14930
    assert distinct_pairs == applicability_rows
    assert year_2024_rows == 2110
    assert con.execute(
        """SELECT COUNT(*)
           FROM fact_manufacturer_communication
           WHERE TRY_CAST(nhtsa_id_number AS BIGINT) IS NULL"""
    ).fetchone()[0] == 0

    artifact_path = TASK_DIR / "private" / "gold_artifact.csv"
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    with artifact_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["communication_row_id", "model_year", "source_row_key"])
        for communication_row_id, model_year, source_row_key in rows:
            w.writerow([communication_row_id, model_year, source_row_key])

    naive_rows = source_rows
    assert applicability_rows != naive_rows

    answer = {
        "source_rows": int(source_rows),
        "applicability_rows": int(applicability_rows),
        "notice_coverage_count": int(multi_rows),
        "companion_rows_2024": int(year_2024_rows),
        "notice_year_key_count": int(distinct_pairs),
    }
    fingerprints = {
        "source_rows": {"correct": int(source_rows), "naive": None, "tol": 0, "context": "rows"},
        "multi_year_source_rows": {"correct": int(multi_rows), "naive": None, "tol": 0, "context": "rows"},
        "applicability_rows_after_split": {"correct": int(applicability_rows), "naive": int(naive_rows), "tol": 0, "context": "rows"},
        "distinct_child_keys": {"correct": int(distinct_pairs), "naive": int(naive_rows), "tol": 0, "context": "rows"},
        "companion_rows_2024": {"correct": int(year_2024_rows), "naive": int(con.execute("SELECT COUNT(*) FROM fact_manufacturer_communication WHERE model_year = '2024'").fetchone()[0]), "tol": 0, "context": "rows"},
    }
    assert fingerprints["applicability_rows_after_split"]["correct"] != fingerprints["applicability_rows_after_split"]["naive"]
    assert fingerprints["distinct_child_keys"]["correct"] != fingerprints["distinct_child_keys"]["naive"]
    assert fingerprints["companion_rows_2024"]["correct"] == 2110
    assert fingerprints["companion_rows_2024"]["correct"] != fingerprints["companion_rows_2024"]["naive"]

    print(json.dumps({
        "task_id": "us_automotive_quality_supply_chain.03",
        "answer": answer,
        "cross_check": "agree:source count, split-token count, and distinct child key count",
        "fingerprints": fingerprints,
    }, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
