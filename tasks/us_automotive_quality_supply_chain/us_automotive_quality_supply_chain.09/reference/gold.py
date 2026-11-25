#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


TASK_ID = "us_automotive_quality_supply_chain.09"
SCENARIO = f"{_DATA_ROOT}/us_automotive_quality_supply_chain"
DB = "output/duckdb/us_automotive_quality_supply_chain.duckdb"


def main():
    os.chdir(SCENARIO)
    con = duckdb.connect(DB, read_only=True)

    total_rows, qualifying, naive, blank_crash, crash_true, fire_true, fire_n, odi_distinct = con.execute(
        """
        SELECT
          COUNT(*)::BIGINT,
          COUNT(*) FILTER (WHERE coalesce(lower(crash), 'false') = 'false')::BIGINT,
          COUNT(*) FILTER (WHERE lower(crash) = 'false')::BIGINT,
          COUNT(*) FILTER (WHERE crash IS NULL)::BIGINT,
          COUNT(*) FILTER (WHERE lower(crash) = 'true')::BIGINT,
          COUNT(*) FILTER (WHERE lower(fire) = 'true')::BIGINT,
          COUNT(*) FILTER (WHERE coalesce(lower(fire), 'false') = 'false')::BIGINT,
          COUNT(DISTINCT odi_number)::BIGINT
        FROM fact_consumer_complaint
        """
    ).fetchone()
    total_rows = int(total_rows)
    qualifying = int(qualifying)
    naive = int(naive)
    blank_crash = int(blank_crash)
    crash_true = int(crash_true)
    fire_true = int(fire_true)
    fire_n = int(fire_n)
    odi_distinct = int(odi_distinct)

    assert total_rows == 849
    assert qualifying == 812
    assert naive == 0
    assert blank_crash == 812
    assert crash_true == 37
    assert fire_true == 4
    assert fire_n == 845
    assert odi_distinct == total_rows
    assert qualifying != naive

    crash_values = con.execute(
        "SELECT crash FROM fact_consumer_complaint ORDER BY odi_number"
    ).fetchall()
    py_qualifying = sum(
        1 for (value,) in crash_values
        if value is None or str(value).strip().lower() == "false"
    )
    py_naive = sum(
        1 for (value,) in crash_values
        if value is not None and str(value).strip().lower() == "false"
    )
    assert py_qualifying == qualifying
    assert py_naive == naive

    fingerprints = {
        "complaint_rows": {
            "correct": total_rows,
            "naive": None,
            "tol": 0,
            "context": "complaint rows",
        },
        "crash_report_count": {
            "correct": qualifying,
            "naive": naive,
            "tol": 0,
            "context": "crash indicator N complaints",
        },
        "blank_crash_indicators": {
            "correct": blank_crash,
            "naive": None,
            "tol": 0,
            "context": "blank crash indicators",
        },
        "crash_true_rows": {
            "correct": crash_true,
            "naive": None,
            "tol": 0,
            "context": "crash-positive complaints",
        },
        "fire_true_rows": {
            "correct": fire_true,
            "naive": None,
            "tol": 0,
            "context": "fire-positive complaints",
        },
        "fire_n_rows": {
            "correct": fire_n,
            "naive": None,
            "tol": 0,
            "context": "fire indicator N complaints",
        },
        "complaint_key_rows": {
            "correct": odi_distinct,
            "naive": None,
            "tol": 0,
            "context": "distinct ODI complaints",
        },
    }
    for ref, fp in fingerprints.items():
        if fp["naive"] is not None:
            assert fp["correct"] != fp["naive"], ref


    result = {
        "task_id": TASK_ID,
        "answer": {"qualifying_complaints": qualifying, "crash_report_count": int(total_rows-qualifying), "complaint_rows": int(total_rows), "crash_true_rows": int(crash_true)},
        "cross_check": "agree:SQL-coalesce-and-independent-crash-column-scan",
        "fingerprints": fingerprints,
    }
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
