import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


TASK_ID = "eu_electricity_market.01"
SCENARIO_ROOT = f"{_DATA_ROOT}/eu_electricity_market"
STANDARD_YEAR_HOURS = 8760


def main():
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect("output/duckdb/eu_electricity_market.duckdb", read_only=True)

    rows = con.execute(
        """
        SELECT year, COUNT(*) AS observed_hours
        FROM dim_time_hour
        GROUP BY year
        ORDER BY year
        """
    ).fetchall()
    assert rows == [(2023, 6600), (2024, 8784), (2025, 8760), (2026, 2160)]
    assert sum(r[1] for r in rows) == 26304
    assert [r[0] for r in rows] == [2023, 2024, 2025, 2026]

    answer_rows = []
    for year, observed in rows:
        pct = round(observed * 100.0 / STANDARD_YEAR_HOURS, 2)
        answer_rows.append(
            {"year": int(year), "observed_hours": int(observed), "coverage_pct": pct}
        )
    answer = {
        "year_coverage": answer_rows,
        "archive_hours_total": int(sum(r[1] for r in rows)),
        "boundary_years": [int(r[0]) for r in rows if int(r[1]) < STANDARD_YEAR_HOURS],
        "standard_year_hours": int(STANDARD_YEAR_HOURS),
    }

    check = con.execute(
        """
        SELECT year, COUNT(DISTINCT ts_utc) AS observed_hours
        FROM fact_load_hourly
        GROUP BY year
        ORDER BY year
        """
    ).fetchall()
    assert check == rows

    naive_all_year_hours = 4 * STANDARD_YEAR_HOURS
    naive_2023_hours = STANDARD_YEAR_HOURS
    naive_2026_hours = STANDARD_YEAR_HOURS
    fingerprints = {
        "archive_year_count": {
            "correct": len(rows), "naive": None, "tol": 0, "context": "years"
        },
        "archive_hour_rows": {
            "correct": sum(r[1] for r in rows), "naive": naive_all_year_hours,
            "tol": 0, "context": "hours"
        },
        "year_2023_observed_hours": {
            "correct": rows[0][1], "naive": naive_2023_hours,
            "tol": 0, "context": "hours"
        },
        "year_2024_observed_hours": {
            "correct": rows[1][1], "naive": STANDARD_YEAR_HOURS,
            "tol": 0, "context": "hours"
        },
        "year_2025_observed_hours": {
            "correct": rows[2][1], "naive": None,
            "tol": 0, "context": "hours"
        },
        "year_2026_observed_hours": {
            "correct": rows[-1][1], "naive": naive_2026_hours,
            "tol": 0, "context": "hours"
        },
        "year_2023_coverage_pct": {
            "correct": answer_rows[0]["coverage_pct"], "naive": 100.0,
            "tol": 0.005, "context": "coverage percent"
        },
        "year_2026_coverage_pct": {
            "correct": answer_rows[-1]["coverage_pct"], "naive": 100.0,
            "tol": 0.005, "context": "coverage percent"
        },
    }
    assert fingerprints["archive_hour_rows"]["correct"] != fingerprints["archive_hour_rows"]["naive"]
    assert fingerprints["year_2023_observed_hours"]["correct"] != fingerprints["year_2023_observed_hours"]["naive"]
    assert fingerprints["year_2024_observed_hours"]["correct"] != fingerprints["year_2024_observed_hours"]["naive"]
    assert fingerprints["year_2026_observed_hours"]["correct"] != fingerprints["year_2026_observed_hours"]["naive"]
    assert abs(fingerprints["year_2023_coverage_pct"]["correct"] - fingerprints["year_2023_coverage_pct"]["naive"]) > fingerprints["year_2023_coverage_pct"]["tol"]
    assert abs(fingerprints["year_2026_coverage_pct"]["correct"] - fingerprints["year_2026_coverage_pct"]["naive"]) > fingerprints["year_2026_coverage_pct"]["tol"]

    print(json.dumps({
        "task_id": TASK_ID,
        "answer": answer,
        "cross_check": "agree:dim_time_hour_vs_fact_load_hourly_distinct_utc_hours",
        "fingerprints": fingerprints,
    }, sort_keys=True, separators=(",", ":")))
    con.close()


if __name__ == "__main__":
    main()
