#!/usr/bin/env python3
"""Gold computation for the mounted weather/flight year coverage audit."""
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")

import glob
import json
import os
__TASKDIR__ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
import re

import duckdb


SCENARIO_ROOT = f"{_DATA_ROOT}/us_aviation_ops"
DB_PATH = os.path.join(SCENARIO_ROOT, "output/duckdb/us_aviation_ops.duckdb")
FLIGHT_GLOB = os.path.join(
    SCENARIO_ROOT,
    "output/datasets/flight_event/tables/bts_ontime/**/*.csv",
)


def main() -> None:
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect(DB_PATH, read_only=True)

    weather_years = [
        int(row[0])
        for row in con.execute(
            "SELECT DISTINCT year FROM fact_weather_hourly "
            "WHERE year IS NOT NULL ORDER BY year"
        ).fetchall()
    ]
    assert weather_years == [2024]

    flight_paths = [
        row[0]
        for row in con.execute("SELECT file FROM glob(?)", [FLIGHT_GLOB]).fetchall()
    ]
    flight_years = sorted(
        {
            int(match.group(1))
            for path in flight_paths
            if (match := re.search(r"year=(\d{4})", path))
        }
    )
    assert flight_years == [2023, 2024, 2025]
    python_years = sorted(
        {
            int(match.group(1))
            for path in glob.glob(FLIGHT_GLOB, recursive=True)
            if (match := re.search(r"year=(\d{4})", path))
        }
    )
    assert python_years == flight_years

    flight_years_without_weather = [
        year for year in flight_years if year not in set(weather_years)
    ]
    assert flight_years_without_weather == [2023, 2025]

    covered_years = len(set(flight_years) & set(weather_years))
    coverage_fraction = round(covered_years / len(flight_years), 4)
    assert covered_years == 1
    assert coverage_fraction == 0.3333

    naive_missing_years = []
    naive_coverage_fraction = 1.0
    assert naive_missing_years != flight_years_without_weather
    assert naive_coverage_fraction != coverage_fraction

    verdict = (
        "complete"
        if not flight_years_without_weather
        else "incomplete_weather_coverage"
    )
    assert verdict == "incomplete_weather_coverage"

    visible_root = os.path.join(__TASKDIR__, "..")
    compact_answer = (
        '"weather_years":[2024],"flight_years":[2023,2024,2025],'
        '"flight_years_without_weather":[2023,2025],'
        '"verdict":"incomplete_weather_coverage"'
    )
    for root, dirs, files in os.walk(visible_root):
        if os.path.abspath(root).startswith(
            os.path.join(visible_root, "tasks/us_aviation_ops.06")
        ):
            dirs[:] = []
            continue
        for name in files:
            path = os.path.join(root, name)
            try:
                text = open(path, "r", encoding="utf-8", errors="ignore").read()
            except OSError:
                continue
            assert compact_answer not in text

    answer = {
        "weather_years": weather_years,
        "flight_years": flight_years,
        "flight_years_without_weather": flight_years_without_weather,
        "verdict": verdict,
    }
    fingerprints = {
        "mounted_weather_year_count": {
            "correct": len(weather_years),
            "naive": len(flight_years),
            "tol": 0,
            "context": "year count",
        },
        "flight_year_min": {
            "correct": flight_years[0],
            "naive": weather_years[0],
            "tol": 0,
            "context": "flight years",
        },
        "uncovered_flight_year_count": {
            "correct": len(flight_years_without_weather),
            "naive": len(naive_missing_years),
            "tol": 0,
            "context": "uncovered years",
        },
        "weather_year_coverage_fraction": {
            "correct": coverage_fraction,
            "naive": naive_coverage_fraction,
            "tol": 0.0001,
            "context": "coverage fraction",
        },
    }
    assert fingerprints["mounted_weather_year_count"]["correct"] != fingerprints["mounted_weather_year_count"]["naive"]
    assert fingerprints["flight_year_min"]["correct"] != fingerprints["flight_year_min"]["naive"]
    assert fingerprints["uncovered_flight_year_count"]["correct"] != fingerprints["uncovered_flight_year_count"]["naive"]
    assert abs(coverage_fraction - naive_coverage_fraction) > fingerprints["weather_year_coverage_fraction"]["tol"]

    print(
        json.dumps(
            {
                "task_id": "us_aviation_ops.06",
                "answer": answer,
                "cross_check": "agree:DuckDB partition glob and Python recursive listing; mounted-view year query",
                "fingerprints": fingerprints,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
    )


if __name__ == "__main__":
    main()
