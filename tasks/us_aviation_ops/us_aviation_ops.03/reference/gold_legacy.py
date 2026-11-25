import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


SCENARIO_ROOT = f"{_DATA_ROOT}/us_aviation_ops"
DB_PATH = os.path.join(SCENARIO_ROOT, "output/duckdb/us_aviation_ops.duckdb")


def main():
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect(DB_PATH, read_only=True)

    scoped = """
        SELECT
            try_cast(Year AS INTEGER) AS flight_year,
            try_cast(Diverted AS DOUBLE) AS diverted,
            try_cast(DivArrDelay AS DOUBLE) AS div_arr_delay,
            try_cast(ArrDelay AS DOUBLE) AS arr_delay
        FROM flight_event_bts_ontime
        WHERE try_cast(Year AS INTEGER) BETWEEN 2023 AND 2025
    """
    row = con.execute(
        f"""
        WITH scoped AS ({scoped})
        SELECT
            count(*) AS period_rows,
            count(*) FILTER (WHERE diverted = 1) AS diverted_flights,
            count(*) FILTER (WHERE diverted = 1 AND div_arr_delay IS NOT NULL)
                AS final_delay_available,
            count(*) FILTER (WHERE diverted = 1 AND arr_delay IS NOT NULL)
                AS arrdelay_only_on_diverted
        FROM scoped
        """
    ).fetchone()
    period_rows, diverted_flights, final_delay_available, arrdelay_only_on_diverted = map(int, row)

    by_year = con.execute(
        f"""
        WITH scoped AS ({scoped})
        SELECT flight_year,
               count(*) FILTER (WHERE diverted = 1) AS diverted_flights,
               count(*) FILTER (WHERE diverted = 1 AND div_arr_delay IS NOT NULL)
                   AS final_delay_available
        FROM scoped
        GROUP BY flight_year
        ORDER BY flight_year
        """
    ).fetchall()
    assert [int(r[0]) for r in by_year] == [2023, 2024, 2025]
    assert sum(int(r[1]) for r in by_year) == diverted_flights
    assert sum(int(r[2]) for r in by_year) == final_delay_available

    assert period_rows == 20928579
    assert diverted_flights == 53309
    assert final_delay_available == 48361
    assert arrdelay_only_on_diverted == 0
    assert final_delay_available != arrdelay_only_on_diverted

    answer = {
        "diverted_flights": diverted_flights,
        "final_arrival_delay_available": final_delay_available,
        "arrival_concept": "DivArrDelay",
    }
    fingerprints = {
        "period_rows": {
            "correct": period_rows,
            "naive": None,
            "tol": 0,
            "context": "rows",
        },
        "diverted_flights": {
            "correct": diverted_flights,
            "naive": None,
            "tol": 0,
            "context": "diverted",
        },
        "final_delay_available": {
            "correct": final_delay_available,
            "naive": arrdelay_only_on_diverted,
            "tol": 0,
            "context": "delay",
        },
        "arrdelay_only_on_diverted": {
            "correct": arrdelay_only_on_diverted,
            "naive": None,
            "tol": 0,
            "context": "ArrDelay diverted",
        },
    }
    out = {
        "task_id": "us_aviation_ops.03",
        "answer": answer,
        "cross_check": "agree:year-partition diversion counts",
        "fingerprints": fingerprints,
    }
    print(json.dumps(out, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
