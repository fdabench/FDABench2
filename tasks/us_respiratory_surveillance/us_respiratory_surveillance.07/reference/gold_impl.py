#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

SCENARIO_ROOT = f"{_DATA_ROOT}/us_respiratory_surveillance"
DB_PATH = "output/duckdb/us_respiratory_surveillance.duckdb"
PARQUET_PATH = "output/datasets/lab_virology/tables/_combined/fact_virology_weekly.parquet"


def main():
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect(DB_PATH, read_only=True)
    con.execute("PRAGMA threads=1")

    total_rows = int(con.execute("SELECT COUNT(*) FROM fact_virology_weekly").fetchone()[0])
    suppressed_rows = int(con.execute(
        "SELECT COUNT(*) FROM fact_virology_weekly WHERE percent_positive='.'"
    ).fetchone()[0])
    paired_missing_counts = int(con.execute(
        """
        SELECT COUNT(*)
        FROM fact_virology_weekly
        WHERE percent_positive='.'
          AND total_specimens IS NULL
          AND positive_count IS NULL
        """
    ).fetchone()[0])
    numeric_rows = int(con.execute(
        "SELECT COUNT(*) FROM fact_virology_weekly WHERE percent_positive <> '.'"
    ).fetchone()[0])
    suppressed_fraction = round(100.0 * suppressed_rows / total_rows, 3)

    assert total_rows == 45414
    assert suppressed_rows == 10842
    assert paired_missing_counts == 10842
    assert numeric_rows == 34572
    assert suppressed_fraction == 23.874

    naive_suppressed_rows = int(con.execute(
        """
        SELECT COUNT(*)
        FROM fact_virology_weekly
        WHERE try_cast(replace(percent_positive, '.', '0') AS DOUBLE) IS NULL
        """
    ).fetchone()[0])
    naive_suppressed_fraction = round(100.0 * naive_suppressed_rows / total_rows, 3)
    naive_paired_missing_counts = int(con.execute(
        """
        SELECT COUNT(*)
        FROM fact_virology_weekly
        WHERE percent_positive='.'
          AND total_specimens IS NOT NULL
          AND positive_count IS NOT NULL
        """
    ).fetchone()[0])
    naive_numeric_rows = int(con.execute(
        """
        SELECT COUNT(*)
        FROM fact_virology_weekly
        WHERE try_cast(replace(percent_positive, '.', '0') AS DOUBLE) IS NOT NULL
        """
    ).fetchone()[0])
    assert naive_suppressed_rows == 0
    assert naive_suppressed_fraction == 0.0
    assert naive_paired_missing_counts == 0
    assert naive_numeric_rows == total_rows
    assert suppressed_rows != naive_suppressed_rows
    assert suppressed_fraction != naive_suppressed_fraction
    assert paired_missing_counts != naive_paired_missing_counts
    assert numeric_rows != naive_numeric_rows

    parquet_total, parquet_suppressed = con.execute(
        """
        SELECT COUNT(*), COUNT(*) FILTER (WHERE percent_positive='.')
        FROM read_parquet(?)
        """,
        [PARQUET_PATH],
    ).fetchone()
    assert int(parquet_total) == total_rows
    assert int(parquet_suppressed) == suppressed_rows

    findings = [
        {
            "defect_kind": "suppression_sentinel",
            "location": "fact_virology_weekly.percent_positive",
            "magnitude": suppressed_rows,
        },
        {
            "defect_kind": "paired_missing_counts",
            "location": "fact_virology_weekly.total_specimens+positive_count",
            "magnitude": paired_missing_counts,
        },
    ]
    answer = {
        "flagged_rows": suppressed_rows,
        "flagged_fraction": suppressed_fraction,
        "treatment": "Retain unavailable records",
        "findings": findings,
    }
    fingerprints = {
        "virology_rows": {"correct": total_rows, "naive": None, "tol": 0, "context": "rows"},
        "suppressed_rows": {"correct": suppressed_rows, "naive": naive_suppressed_rows, "tol": 0, "context": "rows"},
        "suppressed_fraction_percent": {"correct": suppressed_fraction, "naive": naive_suppressed_fraction, "tol": 0.001, "context": "fraction"},
        "suppressed_rows_with_missing_counts": {"correct": paired_missing_counts, "naive": naive_paired_missing_counts, "tol": 0, "context": "counts"},
        "numeric_rows_after_sentinel_handling": {"correct": numeric_rows, "naive": naive_numeric_rows, "tol": 0, "context": "rows"},
    }
    for fp in fingerprints.values():
        if fp["naive"] is not None:
            assert abs(fp["correct"] - fp["naive"]) > fp["tol"]

    out = {
        "task_id": "us_respiratory_surveillance.07",
        "answer": answer,
        "cross_check": "agree:trusted table and parquet sentinel counts",
        "fingerprints": fingerprints,
    }
    print(json.dumps(out, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
