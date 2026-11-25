import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


SCENARIO_ROOT = f"{_DATA_ROOT}/us_aviation_ops"
DB_PATH = os.path.join(SCENARIO_ROOT, "output", "duckdb", "us_aviation_ops.duckdb")


def main() -> None:
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect(DB_PATH, read_only=True)
    try:
        source_rows = int(con.execute("SELECT count(*) FROM fact_weather_hourly").fetchone()[0])
        year_rows = int(
            con.execute(
                "SELECT count(*) FROM fact_weather_hourly WHERE year = 2024"
            ).fetchone()[0]
        )
        katl_rows = int(
            con.execute(
                """
                SELECT count(*)
                FROM fact_weather_hourly
                WHERE airport_icao = 'KATL' AND year = 2024
                """
            ).fetchone()[0]
        )
        assert source_rows == 325783, source_rows
        assert year_rows == 325783, year_rows
        assert katl_rows == 13446, katl_rows

        naive_rows = year_rows
        assert naive_rows != katl_rows

        grouped = con.execute(
            """
            SELECT airport_icao, year, count(*) AS n
            FROM fact_weather_hourly
            WHERE year = 2024
            GROUP BY airport_icao, year
            ORDER BY airport_icao, year
            """
        ).fetchall()
        grouped_katl = [int(n) for airport, yr, n in grouped if airport == "KATL" and int(yr) == 2024]
        assert grouped_katl == [katl_rows], grouped_katl
        assert sum(int(n) for _airport, _yr, n in grouped) == year_rows

        answer = {"observation_count": katl_rows}
        fingerprints = {
            "source_weather_rows": {
                "correct": source_rows,
                "naive": None,
                "tol": 0,
                "context": "weather rows",
            },
            "year_weather_rows": {
                "correct": year_rows,
                "naive": None,
                "tol": 0,
                "context": "2024 rows",
            },
            "katl_weather_rows": {
                "correct": katl_rows,
                "naive": naive_rows,
                "tol": 0,
                "context": "KATL weather rows",
            },
            "answer_observation_count": {
                "correct": katl_rows,
                "naive": naive_rows,
                "tol": 0,
                "context": "observations",
            },
        }
        print(
            json.dumps(
                {
                    "task_id": "us_aviation_ops.b10",
                    "answer": answer,
                    "cross_check": "agree:direct KATL slice and airport-year grouped count",
                    "fingerprints": fingerprints,
                },
                sort_keys=True,
                separators=(",", ":"),
            )
        )
    finally:
        con.close()


if __name__ == "__main__":
    main()
