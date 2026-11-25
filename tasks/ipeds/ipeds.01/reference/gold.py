#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


SCENARIO = f"{_DATA_ROOT}/ipeds"
PARTITION = "output/datasets/raw/C_A/year=2022/part-0.parquet"


def main() -> None:
    os.chdir(SCENARIO)
    con = duckdb.connect("output/duckdb/ipeds.duckdb", read_only=True)

    summary_sql = f"""
        WITH base AS (
            SELECT UNITID, CIPCODE, MAJORNUM, AWLEVEL
            FROM read_parquet('{PARTITION}')
        ),
        key_counts AS (
            SELECT UNITID, CIPCODE, MAJORNUM, AWLEVEL, COUNT(*) AS n
            FROM base
            GROUP BY 1, 2, 3, 4
        ),
        institution_counts AS (
            SELECT UNITID, COUNT(*) AS n
            FROM base
            GROUP BY UNITID
        ),
        totals AS (
            SELECT COUNT(*) AS row_count, COUNT(DISTINCT UNITID) AS institution_count
            FROM base
        ),
        keys AS (
            SELECT COUNT(*) AS key_count,
                   COUNT(*) FILTER (WHERE n > 1) AS duplicate_key_groups,
                   COALESCE(SUM(n - 1) FILTER (WHERE n > 1), 0) AS duplicate_key_rows
            FROM key_counts
        ),
        maximum AS (
            SELECT MAX(n) AS max_cells
            FROM institution_counts
        )
        SELECT row_count, institution_count, key_count,
               duplicate_key_groups, duplicate_key_rows, max_cells
        FROM totals, keys, maximum
    """
    row_count, institution_count, key_count, duplicate_groups, duplicate_rows, max_cells = con.execute(summary_sql).fetchone()
    row_count = int(row_count)
    institution_count = int(institution_count)
    key_count = int(key_count)
    duplicate_groups = int(duplicate_groups)
    duplicate_rows = int(duplicate_rows)
    max_cells = int(max_cells)

    source_rows = con.execute(
        f"SELECT UNITID, CIPCODE, MAJORNUM, AWLEVEL FROM read_parquet('{PARTITION}')"
    ).fetchall()
    py_institutions = {r[0] for r in source_rows}
    py_keys = {(r[0], r[1], r[2], r[3]) for r in source_rows}
    py_counts = {}
    for unitid, _cip, _major, _award in source_rows:
        py_counts[unitid] = py_counts.get(unitid, 0) + 1
    assert len(source_rows) == row_count
    assert len(py_institutions) == institution_count
    assert len(py_keys) == key_count == row_count
    assert max(py_counts.values()) == max_cells

    assert row_count == 300877
    assert institution_count == 6042
    assert key_count == 300877
    assert duplicate_groups == 0
    assert duplicate_rows == 0
    assert max_cells == 769

    naive_reporting_cells, naive_max_cells = con.execute(
        f"""
        SELECT COUNT(*) AS collapsed_rows, MAX(n) AS collapsed_max
        FROM (
            SELECT UNITID, COUNT(*) AS n
            FROM (SELECT DISTINCT UNITID FROM read_parquet('{PARTITION}'))
            GROUP BY UNITID
        )
        """
    ).fetchone()
    naive_reporting_cells = int(naive_reporting_cells)
    naive_max_cells = int(naive_max_cells)
    assert naive_reporting_cells == 6042
    assert naive_max_cells == 1
    assert row_count != naive_reporting_cells
    assert max_cells != naive_max_cells

    fingerprints = {
        "reporting_cell_rows": {
            "correct": row_count,
            "naive": naive_reporting_cells,
            "tol": 0,
            "context": "rows",
        },
        "distinct_grain_keys": {
            "correct": key_count,
            "naive": naive_reporting_cells,
            "tol": 0,
            "context": "keys",
        },
        "institution_count": {
            "correct": institution_count,
            "naive": None,
            "tol": 0,
            "context": "institutions",
        },
        "max_cells_for_institution": {
            "correct": max_cells,
            "naive": naive_max_cells,
            "tol": 0,
            "context": "cells",
        },
        "duplicate_grain_rows": {
            "correct": duplicate_rows,
            "naive": None,
            "tol": 0,
            "context": "duplicate rows",
        },
    }
    for ref, fp in fingerprints.items():
        if fp["naive"] is not None:
            assert abs(fp["correct"] - fp["naive"]) > fp["tol"], ref

    answer = {
        "reporting_cells": row_count,
        "institutions": institution_count,
        "max_cells_per_institution": max_cells,
        "distinct_grain_keys": key_count,
        "duplicate_grain_rows": duplicate_rows,
    }
    print(json.dumps({
        "task_id": "ipeds.01",
        "answer": answer,
        "cross_check": "agree:C_A row count, Python grain-key set, and institution frequency maximum",
        "fingerprints": fingerprints,
    }, sort_keys=True, separators=(",", ":")))
    con.close()


if __name__ == "__main__":
    main()
