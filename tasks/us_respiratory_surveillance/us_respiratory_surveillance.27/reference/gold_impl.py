import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


TASK_ID = "us_respiratory_surveillance.27"
DB = f"{_DATA_ROOT}/us_respiratory_surveillance/output/duckdb/us_respiratory_surveillance.duckdb"


def main():
    os.chdir(f"{_DATA_ROOT}/us_respiratory_surveillance")
    con = duckdb.connect(DB, read_only=True)

    station_dimension_rows = con.execute(
        "SELECT COUNT(*) FROM dim_weather_station"
    ).fetchone()[0]
    represented_entities = con.execute(
        "SELECT COUNT(DISTINCT state_code) FROM dim_weather_station WHERE state_code IS NOT NULL"
    ).fetchone()[0]
    station_count = con.execute(
        """
        SELECT COUNT(DISTINCT station_id)
        FROM dim_weather_station
        WHERE state_code IS NOT NULL AND station_id IS NOT NULL
        """
    ).fetchone()[0]
    max_stations_per_entity = con.execute(
        """
        SELECT MAX(n)
        FROM (
          SELECT state_code, COUNT(DISTINCT station_id) AS n
          FROM dim_weather_station
          WHERE state_code IS NOT NULL
          GROUP BY state_code
        )
        """
    ).fetchone()[0]
    entity_station_pairs = con.execute(
        """
        SELECT COUNT(*)
        FROM (
          SELECT DISTINCT state_code, station_id
          FROM dim_weather_station
          WHERE state_code IS NOT NULL AND station_id IS NOT NULL
        )
        """
    ).fetchone()[0]
    daily_weather_rows = con.execute(
        "SELECT COUNT(*) FROM fact_weather_station_daily"
    ).fetchone()[0]
    all_state_dimension_rows = con.execute("SELECT COUNT(*) FROM dim_state").fetchone()[0]

    naive_daily_rows_as_stations = daily_weather_rows
    naive_all_dimension_states = all_state_dimension_rows

    assert station_dimension_rows == 51
    assert represented_entities == 51
    assert station_count == 51
    assert max_stations_per_entity == 1
    assert entity_station_pairs == 51
    assert daily_weather_rows == 61726
    assert all_state_dimension_rows == 63
    assert naive_daily_rows_as_stations != station_count
    assert naive_all_dimension_states != station_count

    grouped_entities, grouped_stations = con.execute(
        """
        SELECT COUNT(*), COUNT(DISTINCT station_id)
        FROM (
          SELECT state_code, MIN(station_id) AS station_id
          FROM dim_weather_station
          WHERE state_code IS NOT NULL AND station_id IS NOT NULL
          GROUP BY state_code
        )
        """
    ).fetchone()
    assert grouped_entities == represented_entities
    assert grouped_stations == station_count
    con.close()

    answer = {
        "station_count": int(station_count),
        "interpretation_code": "one_station_proxy_not_state_average",
    }
    fingerprints = {
        "station_dimension_rows": {
            "correct": int(station_dimension_rows),
            "naive": None,
            "tol": 0,
            "context": "station dimension rows",
        },
        "represented_entities": {
            "correct": int(represented_entities),
            "naive": int(naive_all_dimension_states),
            "tol": 0,
            "context": "entities",
        },
        "distinct_stations": {
            "correct": int(station_count),
            "naive": int(naive_daily_rows_as_stations),
            "tol": 0,
            "context": "stations",
        },
        "max_stations_per_entity": {
            "correct": int(max_stations_per_entity),
            "naive": None,
            "tol": 0,
            "context": "stations per entity",
        },
        "entity_station_pairs": {
            "correct": int(entity_station_pairs),
            "naive": None,
            "tol": 0,
            "context": "entity-station pairs",
        },
        "daily_weather_rows": {
            "correct": int(daily_weather_rows),
            "naive": None,
            "tol": 0,
            "context": "daily weather rows",
        },
        "all_state_dimension_rows": {
            "correct": int(all_state_dimension_rows),
            "naive": None,
            "tol": 0,
            "context": "state dimension rows",
        },
    }
    result = {
        "task_id": TASK_ID,
        "answer": answer,
        "cross_check": "agree:direct distinct station count and grouped entity census",
        "fingerprints": fingerprints,
    }
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
