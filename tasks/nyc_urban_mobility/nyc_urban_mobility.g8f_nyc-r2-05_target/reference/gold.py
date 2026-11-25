import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

TASK_ID = "nyc_urban_mobility.g8f_nyc-r2-05_target"
SCENARIO = f"{_DATA_ROOT}/nyc_urban_mobility"
old = os.getcwd()
os.chdir(SCENARIO)
try:
    con = duckdb.connect("output/duckdb/nyc_urban_mobility.duckdb", read_only=True)
    rel = "read_parquet('output/datasets/trip_event/raw/fhvhv/fhvhv_tripdata_2025-03.parquet')"
    q = f"""
      WITH b AS (
        SELECT coalesce(z.borough, 'unknown') AS borough,
               count(*) AS total_trips,
               count(*) FILTER (WHERE t.shared_request_flag = 'N' AND t.shared_match_flag = 'Y') AS reviewed_trip_count,
               avg(t.trip_miles) FILTER (WHERE t.shared_request_flag = 'N' AND t.shared_match_flag = 'Y') AS reviewed_mean_trip_miles,
               count(*) FILTER (WHERE t.shared_request_flag = 'N' AND t.shared_match_flag = 'Y'
                   AND d.zone IN ('JFK Airport', 'LaGuardia Airport', 'Newark Airport')) AS reviewed_airport_dropoffs
        FROM {rel} t
        LEFT JOIN dim_taxi_zone z ON try_cast(t.PULocationID AS BIGINT) = z.locationid
        LEFT JOIN dim_taxi_zone d ON try_cast(t.DOLocationID AS BIGINT) = d.locationid
        GROUP BY 1
      )
      SELECT borough, total_trips, reviewed_trip_count,
             round(reviewed_trip_count::DOUBLE / total_trips, 6),
             round(reviewed_mean_trip_miles, 6), reviewed_airport_dropoffs
      FROM b ORDER BY borough
    """
    rows = con.execute(q).fetchall()
    boroughs = [{"borough": str(b), "total_trips": int(n),
                 "reviewed_trip_count": int(m),
                 "reviewed_trip_rate": float(rate),
                 "reviewed_mean_trip_miles": float(avg) if avg is not None else None,
                 "reviewed_airport_dropoffs": int(ap)}
                for b, n, m, rate, avg, ap in rows]
    total = sum(x["total_trips"] for x in boroughs)
    delivered = sum(x["reviewed_trip_count"] for x in boroughs)
    airport = sum(x["reviewed_airport_dropoffs"] for x in boroughs)
    priority = max(boroughs, key=lambda x: (x["reviewed_trip_count"], x["borough"]))["borough"]
    answer = {"boroughs": boroughs, "total_trips": total,
              "reviewed_trip_count": delivered,
              "reviewed_trip_rate": round(delivered / total, 6) if total else 0.0,
              "priority_borough": priority,
              "reviewed_airport_dropoffs": airport}
    fingerprints = {
        "reviewed_trip_count": {"correct": delivered,
            "naive": int(con.execute(f"SELECT count(*) FROM {rel} WHERE shared_request_flag='Y'").fetchone()[0]),
            "tol": 0, "context": "match Y with request N"},
        "reviewed_airport_dropoffs": {"correct": airport, "naive": 0, "tol": 0,
            "context": "dropoff zone enrichment"}}
    print(json.dumps({"task_id": TASK_ID, "answer": answer, "fingerprints": fingerprints}, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
finally:
    try:
        con.close()
    except Exception:
        pass
    os.chdir(old)
