#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


SCENARIO_ROOT = f"{_DATA_ROOT}/us_aviation_ops"
DB_PATH = "output/duckdb/us_aviation_ops.duckdb"


def main():
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect(DB_PATH, read_only=True)

    row = con.execute(
        """
        WITH typed AS (
          SELECT
            try_cast(Cancelled AS INTEGER) AS cancelled,
            try_cast(DepDelayMinutes AS DOUBLE) AS dep_delay_minutes,
            try_cast(ArrDelayMinutes AS DOUBLE) AS arr_delay_minutes
          FROM flight_event_bts_ontime
          WHERE Year BETWEEN 2023 AND 2025
        )
        SELECT
          count(*) FILTER (WHERE cancelled = 1) AS cancelled_flights,
          count(*) FILTER (WHERE cancelled = 1 AND dep_delay_minutes IS NULL)
            AS departure_missing,
          count(*) FILTER (WHERE cancelled = 1 AND arr_delay_minutes IS NULL)
            AS arrival_missing,
          count(*) FILTER (WHERE cancelled = 1 AND dep_delay_minutes IS NOT NULL)
            AS departure_observed,
          count(*) FILTER (WHERE cancelled = 1 AND arr_delay_minutes IS NOT NULL)
            AS arrival_observed,
          count(*) AS source_rows
        FROM typed
        """
    ).fetchone()
    (
        cancelled_flights,
        departure_missing,
        arrival_missing,
        departure_observed,
        arrival_observed,
        source_rows,
    ) = row

    assert source_rows == 20928579
    assert cancelled_flights == 287134
    assert departure_missing == 276090
    assert arrival_missing == 287134
    assert departure_observed == 11044
    assert arrival_observed == 0

    departure_share = departure_missing / cancelled_flights
    arrival_share = arrival_missing / cancelled_flights
    assert round(departure_share, 10) == round(0.9615371220405804, 10)
    assert arrival_share == 1.0

    naive_departure_missing_share = 0.0
    naive_arrival_missing_share = 0.0
    naive_departure_observed = cancelled_flights
    assert departure_share != naive_departure_missing_share
    assert arrival_share != naive_arrival_missing_share
    assert departure_observed != naive_departure_observed

    yearly = con.execute(
        """
        WITH typed AS (
          SELECT
            Year AS year,
            try_cast(Cancelled AS INTEGER) AS cancelled,
            try_cast(DepDelayMinutes AS DOUBLE) AS dep_delay_minutes,
            try_cast(ArrDelayMinutes AS DOUBLE) AS arr_delay_minutes
          FROM flight_event_bts_ontime
          WHERE Year BETWEEN 2023 AND 2025
        )
        SELECT
          year,
          count(*) FILTER (WHERE cancelled = 1) AS cancelled,
          count(*) FILTER (WHERE cancelled = 1 AND dep_delay_minutes IS NULL)
            AS departure_missing,
          count(*) FILTER (WHERE cancelled = 1 AND arr_delay_minutes IS NULL)
            AS arrival_missing
        FROM typed
        GROUP BY year
        ORDER BY year
        """
    ).fetchall()
    assert [int(r[0]) for r in yearly] == [2023, 2024, 2025]
    assert sum(int(r[1]) for r in yearly) == cancelled_flights
    assert sum(int(r[2]) for r in yearly) == departure_missing
    assert sum(int(r[3]) for r in yearly) == arrival_missing

    answer = {
        "cancelled_flights": int(cancelled_flights),
        "departure_delay_missing_share": round(departure_share, 4),
        "arrival_delay_missing_share": round(arrival_share, 4),
        "implication": "model_missingness_explicitly",
    }
    fingerprints = {
        "source_flight_rows": {
            "correct": int(source_rows),
            "naive": None,
            "tol": 0,
            "context": "flight rows",
        },
        "cancelled_flight_rows": {
            "correct": int(cancelled_flights),
            "naive": None,
            "tol": 0,
            "context": "cancelled flights",
        },
        "departure_missing_rows": {
            "correct": int(departure_missing),
            "naive": 0,
            "tol": 0,
            "context": "departure delay rows",
        },
        "arrival_missing_rows": {
            "correct": int(arrival_missing),
            "naive": 0,
            "tol": 0,
            "context": "arrival delay rows",
        },
        "departure_observed_rows": {
            "correct": int(departure_observed),
            "naive": int(naive_departure_observed),
            "tol": 0,
            "context": "departure delay observations",
        },
        "departure_missing_share": {
            "correct": round(departure_share, 6),
            "naive": naive_departure_missing_share,
            "tol": 0.000001,
            "context": "missing fraction",
        },
        "arrival_missing_share": {
            "correct": round(arrival_share, 6),
            "naive": naive_arrival_missing_share,
            "tol": 0.000001,
            "context": "missing fraction",
        },
        "year_partition_cancelled_sum": {
            "correct": int(cancelled_flights),
            "naive": None,
            "tol": 0,
            "context": "yearly cancellation rows",
        },
    }
    for fp in fingerprints.values():
        if fp["naive"] is not None:
            assert abs(fp["correct"] - fp["naive"]) > fp["tol"]

    output = {
        "task_id": "us_aviation_ops.02",
        "answer": answer,
        "cross_check": "agree:year-partition cancellation and missingness totals",
        "fingerprints": fingerprints,
    }
    print(json.dumps(output, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
