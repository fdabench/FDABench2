#!/usr/bin/env python3
"""Deterministic gold computation for the weather station-hour coverage query."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")

import json
import os

import duckdb


SCENARIO_ROOT = f"{_DATA_ROOT}/us_aviation_ops"
DB_PATH = os.path.join(SCENARIO_ROOT, "output/duckdb/us_aviation_ops.duckdb")


def main() -> None:
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect(DB_PATH, read_only=True)

    observation_rows = int(
        con.execute(
            "SELECT count(*) FROM fact_weather_hourly WHERE year = 2024"
        ).fetchone()[0]
    )
    assert observation_rows == 325783

    weather_years = [
        int(r[0])
        for r in con.execute(
            "SELECT DISTINCT year FROM fact_weather_hourly ORDER BY year"
        ).fetchall()
    ]
    assert weather_years == [2024]

    distinct_station_hours, duplicate_groups, excess_rows = con.execute(
        """
        WITH observations AS (
            SELECT station_id,
                   date_trunc('hour', try_cast(observation_datetime_utc AS TIMESTAMP)) AS station_hour
            FROM fact_weather_hourly
            WHERE year = 2024
        ), grouped AS (
            SELECT station_id, station_hour, count(*) AS n
            FROM observations
            GROUP BY station_id, station_hour
        )
        SELECT count(*) AS distinct_station_hours,
               count(*) FILTER (WHERE n > 1) AS duplicate_groups,
               sum(n - 1) AS excess_rows
        FROM grouped
        """
    ).fetchone()
    distinct_station_hours = int(distinct_station_hours)
    duplicate_groups = int(duplicate_groups)
    excess_rows = int(excess_rows)
    assert distinct_station_hours == 210494
    assert duplicate_groups == 91262
    assert excess_rows == 115289

    cross_checked_keys = int(
        con.execute(
            """
            SELECT count(DISTINCT station_id || '|' ||
                         strftime('%Y-%m-%d %H',
                                  try_cast(observation_datetime_utc AS TIMESTAMP)))
            FROM fact_weather_hourly
            WHERE year = 2024
            """
        ).fetchone()[0]
    )
    assert cross_checked_keys == distinct_station_hours

    flight_years = [
        int(r[0])
        for r in con.execute(
            "SELECT DISTINCT Year FROM flight_event_bts_ontime ORDER BY Year"
        ).fetchall()
    ]
    assert flight_years == [2023, 2024, 2025]
    flight_years_without_weather = [y for y in flight_years if y not in weather_years]
    assert flight_years_without_weather == [2023, 2025]

    naive_station_hours = observation_rows
    naive_years_without_weather = []
    assert naive_station_hours != distinct_station_hours
    assert naive_years_without_weather != flight_years_without_weather

    answer = {
        "distinct_station_hours": distinct_station_hours,
        "flight_years_without_weather": flight_years_without_weather,
    }
    fingerprints = {
        "weather_observation_rows": {
            "correct": observation_rows,
            "naive": None,
            "tol": 0,
            "context": "weather rows",
        },
        "distinct_station_hours": {
            "correct": distinct_station_hours,
            "naive": naive_station_hours,
            "tol": 0,
            "context": "station-hours",
        },
        "duplicate_station_hour_groups": {
            "correct": duplicate_groups,
            "naive": 0,
            "tol": 0,
            "context": "duplicate groups",
        },
        "duplicate_excess_rows": {
            "correct": excess_rows,
            "naive": 0,
            "tol": 0,
            "context": "extra rows",
        },
        "weather_year_count": {
            "correct": len(weather_years),
            "naive": None,
            "tol": 0,
            "context": "weather years",
        },
        "flight_year_count": {
            "correct": len(flight_years),
            "naive": None,
            "tol": 0,
            "context": "flight years",
        },
        "flight_years_without_weather_count": {
            "correct": len(flight_years_without_weather),
            "naive": len(naive_years_without_weather),
            "tol": 0,
            "context": "years without weather",
        },
        "uncovered_flight_year_earliest": {
            "correct": flight_years_without_weather[0],
            "naive": None,
            "tol": 0,
            "context": "flight years",
        },
        "uncovered_flight_year_latest": {
            "correct": flight_years_without_weather[-1],
            "naive": None,
            "tol": 0,
            "context": "flight years",
        },
    }
    print(json.dumps({
        "task_id": "us_aviation_ops.18",
        "answer": answer,
        "cross_check": "agree:date-trunc-and-formatted-UTC-hour-keys;year-set-difference",
        "fingerprints": fingerprints,
    }, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
