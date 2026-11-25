#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
from decimal import Decimal, ROUND_HALF_UP

import duckdb


SCENARIO = f"{_DATA_ROOT}/ipeds"


def nearest_dollar(value: float) -> int:
    return int(Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def main() -> None:
    os.chdir(SCENARIO)
    con = duckdb.connect("output/duckdb/ipeds.duckdb", read_only=True)

    row = con.execute(
        """
        SELECT
          COUNT(*) AS snapshot_rows,
          COUNT(*) FILTER (WHERE TRY_CAST(cost_attendance AS DOUBLE) IS NOT NULL) AS available_cost_rows,
          COUNT(*) FILTER (WHERE TRY_CAST(cost_attendance AS DOUBLE) IS NULL) AS invalid_cost_rows,
          COUNT(*) FILTER (WHERE cost_attendance = 'NA') AS na_rows,
          SUM(TRY_CAST(cost_attendance AS DOUBLE)) AS cost_sum,
          AVG(TRY_CAST(cost_attendance AS DOUBLE)) AS cost_mean,
          MEDIAN(TRY_CAST(cost_attendance AS DOUBLE)) AS cost_median
        FROM fact_scorecard_institution
        """
    ).fetchone()
    snapshot_rows, available_rows, invalid_rows, na_rows, cost_sum, cost_mean, cost_median = row
    snapshot_rows = int(snapshot_rows)
    available_rows = int(available_rows)
    invalid_rows = int(invalid_rows)
    na_rows = int(na_rows)
    cost_sum = float(cost_sum)
    cost_mean = float(cost_mean)
    cost_median = float(cost_median)

    values = [
        value
        for (value,) in con.execute(
            """
            SELECT cost_attendance
            FROM fact_scorecard_institution
            WHERE TRY_CAST(cost_attendance AS DOUBLE) IS NOT NULL
            ORDER BY unitid, cost_attendance
            """
        ).fetchall()
    ]
    decimal_values = [Decimal(value) for value in values]
    decimal_sum = sum(decimal_values, Decimal("0"))
    decimal_mean = decimal_sum / Decimal(len(decimal_values))
    assert len(values) == available_rows
    assert abs(float(decimal_sum) - cost_sum) < 1e-9
    assert abs(float(decimal_mean) - cost_mean) < 1e-9

    assert snapshot_rows == 6273
    assert available_rows == 3199
    assert invalid_rows == 3074
    assert na_rows == 3074
    assert cost_sum == 101251791.0
    assert cost_mean == 31651.0756486402
    assert cost_median == 25367.0

    national_cost = nearest_dollar(cost_mean)
    naive_median = nearest_dollar(cost_median)
    naive_cents_as_dollars = nearest_dollar(cost_mean / 100.0)
    assert national_cost == 31651
    assert naive_median == 25367
    assert naive_cents_as_dollars == 317
    assert national_cost != naive_median
    assert national_cost != naive_cents_as_dollars

    fingerprints = {
        "snapshot_rows": {
            "correct": snapshot_rows,
            "naive": None,
            "tol": 0,
            "context": "rows",
        },
        "available_cost_rows": {
            "correct": available_rows,
            "naive": snapshot_rows,
            "tol": 0,
            "context": "cost rows",
        },
        "invalid_cost_tokens": {
            "correct": invalid_rows,
            "naive": 0,
            "tol": 0,
            "context": "NA costs",
        },
        "published_cost_sum": {
            "correct": cost_sum,
            "naive": None,
            "tol": 0.01,
            "context": "dollars",
        },
        "published_cost_mean": {
            "correct": cost_mean,
            "naive": cost_median,
            "tol": 0.01,
            "context": "dollars",
        },
        "published_cost_rounded": {
            "correct": national_cost,
            "naive": naive_median,
            "tol": 0,
            "context": "dollars",
        },
        "cents_misread_rounded": {
            "correct": national_cost,
            "naive": naive_cents_as_dollars,
            "tol": 0,
            "context": "dollars",
        },
    }
    for ref, fingerprint in fingerprints.items():
        if fingerprint["naive"] is not None:
            assert abs(fingerprint["correct"] - fingerprint["naive"]) > fingerprint["tol"], ref

    answer = {"national_cost": national_cost, "available_cost_rows": available_rows, "invalid_cost_tokens": invalid_rows, "published_cost_mean": cost_mean}
    print(
        json.dumps(
            {
                "task_id": "ipeds.08",
                "answer": answer,
                "cross_check": "agree:DuckDB mean, exact Decimal sum/count, and NA-sentinel exclusion",
                "fingerprints": fingerprints,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
    )
    con.close()


if __name__ == "__main__":
    main()
