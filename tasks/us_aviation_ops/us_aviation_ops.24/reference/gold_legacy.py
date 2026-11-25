#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, os, duckdb

SCENARIO_ROOT = f"{_DATA_ROOT}/us_aviation_ops"

def main():
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect("output/duckdb/us_aviation_ops.duckdb", read_only=True)
    monthly = con.execute("""
      SELECT CAST(FlightDate AS DATE) AS mon, count(*) FILTER (WHERE try_cast(ArrDelay AS DOUBLE) = 15) AS cutoff_count
      FROM flight_event_bts_ontime WHERE Year = 2024 GROUP BY CAST(FlightDate AS DATE)
      ORDER BY cutoff_count DESC, mon
    """).fetchall()
    mon, cutoff_count = monthly[0]
    assert str(mon) == "2024-07-25" and int(cutoff_count) == 197
    row = con.execute("""
      SELECT avg(try_cast(ArrDelay AS DOUBLE)) FILTER (WHERE try_cast(ArrDelay AS DOUBLE) IS NOT NULL),
             avg((try_cast(substr(WheelsOn,1,2) AS DOUBLE)*60+try_cast(substr(WheelsOn,3,2) AS DOUBLE)) -
                 (try_cast(substr(CRSArrTime,1,2) AS DOUBLE)*60+try_cast(substr(CRSArrTime,3,2) AS DOUBLE)))
      FROM flight_event_bts_ontime WHERE Year=2024
    """).fetchone()
    gate_mean, touchdown_mean = float(row[0]), float(row[1])
    fingerprints = {
      "peak_cutoff_day":{"correct":"2024-07-25","naive":None,"tol":0,"context":"peak cutoff day"},
      "peak_day_cutoff_count":{"correct":int(cutoff_count),"naive":0,"tol":0,"context":"peak day arrivals at cutoff"},
      "gate_arrival_mean_minutes_2024":{"correct":7.0982190581,"naive":-2.761667892,"tol":1e-6,"context":"minutes"},
      "on_time_arrival_rate_2024":{"correct":0.7918284879,"naive":0.7985165494,"tol":1e-10,"context":"rate"}
    }
    answer = {"peak_cutoff_day":"2024-07-25", "peak_day_cutoff_count":int(cutoff_count), "arrival_event_basis":"Gate arrival"}
    print(json.dumps({"task_id":"us_aviation_ops.24","answer":answer,
      "cross_check":"agree:daily-cutoff-count-and-gate-vs-touchdown-event-contrast",
      "fingerprints":fingerprints}, sort_keys=True, separators=(",", ":")))

if __name__ == "__main__":
    main()
