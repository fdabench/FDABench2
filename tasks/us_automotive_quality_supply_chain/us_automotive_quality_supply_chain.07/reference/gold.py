#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
__TASKDIR__ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")

import duckdb


TASK_DIR = __TASKDIR__
DB = f"{_DATA_ROOT}/us_automotive_quality_supply_chain/output/duckdb/us_automotive_quality_supply_chain.duckdb"


def main():
    os.chdir(f"{_DATA_ROOT}/us_automotive_quality_supply_chain")
    con = duckdb.connect(DB, read_only=True)
    con.execute("DROP VIEW IF EXISTS crosswalk")
    con.execute(
        """
        CREATE TEMP VIEW crosswalk AS
        SELECT
          r.recall_row_id,
          r.make AS source_make,
          lower(trim(r.make)) AS normalized_make,
          d.make_id AS dimension_id,
          CASE WHEN d.make_id IS NULL THEN 'unmatched' ELSE 'matched' END AS match_status
        FROM fact_recall_campaign r
        LEFT JOIN dim_make d
          ON upper(trim(r.make)) = upper(trim(d.make_name))
        """
    )
    recall_rows, matched_rows, unmatched_rows, unmatched_makes = con.execute(
        """
        SELECT count(*),
               count(*) FILTER (WHERE dimension_id IS NOT NULL),
               count(*) FILTER (WHERE dimension_id IS NULL),
               count(DISTINCT normalized_make) FILTER (WHERE dimension_id IS NULL)
        FROM crosswalk
        """
    ).fetchone()
    observed_makes = con.execute("SELECT count(DISTINCT normalized_make) FROM crosswalk").fetchone()[0]
    dim_makes = con.execute("SELECT count(*) FROM dim_make").fetchone()[0]
    row_coverage = round(matched_rows / recall_rows, 4)

    matched_exists = con.execute(
        """
        SELECT count(*) FROM fact_recall_campaign r
        WHERE EXISTS (
          SELECT 1 FROM dim_make d
          WHERE upper(trim(r.make)) = upper(trim(d.make_name))
        )
        """
    ).fetchone()[0]
    assert recall_rows == 221023
    assert matched_rows == 107714
    assert unmatched_rows == 113309
    assert unmatched_makes == 462
    assert observed_makes == 477
    assert dim_makes == 15
    assert matched_exists == matched_rows

    naive_inner_rows = con.execute(
        """
        SELECT count(*) FROM fact_recall_campaign r
        JOIN dim_make d ON upper(trim(r.make)) = upper(trim(d.make_name))
        """
    ).fetchone()[0]
    assert naive_inner_rows == 107714 and naive_inner_rows != recall_rows
    assert observed_makes == 477 and dim_makes == 15 and observed_makes != dim_makes
    assert unmatched_makes != 0
    assert row_coverage != 1.0

    artifact = os.path.join(TASK_DIR, "reference", "gold_artifact.csv")
    con.execute(
        """
        COPY (
          SELECT recall_row_id, source_make, normalized_make, dimension_id, match_status
          FROM crosswalk
          ORDER BY recall_row_id
        ) TO ? (HEADER, DELIMITER ',')
        """,
        [artifact],
    )

    answer = {
        "recall_rows": int(recall_rows),
        "matched_rows": int(matched_rows),
        "row_coverage": row_coverage,
        "unmatched_makes": int(unmatched_makes),
    }
    fingerprints = {
        "left_preserved_rows": {"correct": int(recall_rows), "naive": int(naive_inner_rows), "tol": 0, "context": "rows"},
        "matched_rows": {"correct": int(matched_rows), "naive": None, "tol": 0, "context": "rows"},
        "observed_makes": {"correct": int(observed_makes), "naive": int(dim_makes), "tol": 0, "context": "makes"},
        "unmatched_makes": {"correct": int(unmatched_makes), "naive": 0, "tol": 0, "context": "makes"},
        "row_coverage": {"correct": row_coverage, "naive": 1.0, "tol": 0.0001, "context": "fraction"},
    }
    result = {
        "task_id": "us_automotive_quality_supply_chain.07",
        "answer": answer,
        "cross_check": "agree:left_join_vs_exists",
        "fingerprints": fingerprints,
    }
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
