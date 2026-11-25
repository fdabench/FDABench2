#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os

import duckdb


SCENARIO = f"{_DATA_ROOT}/us_aviation_ops"
DB = SCENARIO + "/output/duckdb/us_aviation_ops.duckdb"
PARQUET = SCENARIO + "/output/datasets/weather/tables/fact_weather_hourly/year=2024/fact_weather_hourly_2024.parquet"


def metrics(con, relation):
    q = f"""
    WITH x AS (
      SELECT trim(coalesce(hourly_precipitation_inches, '')) AS p,
             trim(coalesce(hourly_visibility_miles, '')) AS v
      FROM {relation}
    )
    SELECT
      count(*) AS rows_total,
      count(*) FILTER (WHERE regexp_matches(p, '^[0-9]+(\\.[0-9]+)?$')
                       AND try_cast(p AS DOUBLE) > 0) AS numeric_events,
      count(*) FILTER (WHERE p = 'T') AS trace_events,
      count(*) FILTER (WHERE (regexp_matches(p, '^[0-9]+(\\.[0-9]+)?$')
                             AND try_cast(p AS DOUBLE) > 0) OR p = 'T') AS event_rows,
      count(*) FILTER (WHERE v <> '' AND try_cast(v AS DOUBLE) IS NULL) AS qualified_visibility
    FROM x
    """
    return con.execute(q).fetchone()


def main():
    os.chdir(SCENARIO)
    con = duckdb.connect(DB, read_only=True)
    rows_total, numeric_events, trace_events, event_rows, qualified_visibility = metrics(
        con, "fact_weather_hourly"
    )
    p_rows_total, p_numeric, p_trace, p_event_rows, p_qualified = metrics(
        con, f"read_parquet('{PARQUET}')"
    )
    assert rows_total == 325783
    assert numeric_events == 20034
    assert trace_events == 18039
    assert event_rows == 38073
    assert qualified_visibility == 877
    assert (rows_total, numeric_events, trace_events, event_rows, qualified_visibility) == (
        p_rows_total, p_numeric, p_trace, p_event_rows, p_qualified
    )

    share = event_rows / rows_total
    naive_share = numeric_events / rows_total
    assert round(share, 6) == 0.116866
    assert abs(share - naive_share) > 1e-12
    naive_qualified = 0
    assert qualified_visibility != naive_qualified

    answer = {
        "precipitation_event_share": round(share, 6),
        "qualified_visibility_count": qualified_visibility,
        "evidence_path": "submission/weather_event_evidence.csv",
    }
    fingerprints = {
        "weather_observation_rows": {"correct": rows_total, "naive": None, "tol": 0, "context": "observations"},
        "numeric_precipitation_events": {"correct": numeric_events, "naive": None, "tol": 0, "context": "precipitation events"},
        "trace_precipitation_events": {"correct": trace_events, "naive": 0, "tol": 0, "context": "trace events"},
        "precipitation_event_rows": {"correct": event_rows, "naive": numeric_events, "tol": 0, "context": "event rows"},
        "precipitation_event_share": {"correct": share, "naive": naive_share, "tol": 1e-9, "context": "fraction"},
        "qualified_visibility_rows": {"correct": qualified_visibility, "naive": naive_qualified, "tol": 0, "context": "visibility observations"},
    }
    print(json.dumps({"task_id": "us_aviation_ops.25", "answer": answer,
                      "cross_check": "agree:2024 weather view and direct parquet aggregation",
                      "fingerprints": fingerprints}, separators=(",", ":")))


if __name__ == "__main__":
    main()
