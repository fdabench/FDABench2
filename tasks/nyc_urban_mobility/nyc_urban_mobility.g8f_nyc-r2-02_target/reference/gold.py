import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, os
import duckdb

SCENARIO = f"{_DATA_ROOT}/nyc_urban_mobility"
os.chdir(SCENARIO)
con = duckdb.connect("output/duckdb/nyc_urban_mobility.duckdb", read_only=True)
q = """
WITH b AS (
  SELECT station_complex_id, try_cast(locationid AS BIGINT) AS locationid,
         try_cast(distance_mi AS DOUBLE) AS distance_mi
  FROM bridge_mta_station_taxi_zone
), j AS (
  SELECT b.*, s.station_complex_name, s.borough, z.zone, z.borough AS zone_borough
  FROM b LEFT JOIN dim_mta_station s ON b.station_complex_id=s.station_complex_id
         LEFT JOIN dim_taxi_zone z ON b.locationid=z.locationid
)
SELECT count(*) AS mapping_rows, count(DISTINCT station_complex_id) AS station_ids,
       count(*) FILTER (WHERE station_complex_name IS NOT NULL) AS matched_rows,
       count(*) FILTER (WHERE station_complex_name IS NULL) AS unmatched_rows,
       count(DISTINCT station_complex_id) FILTER (WHERE station_complex_name IS NOT NULL) AS matched_station_ids,
       count(DISTINCT station_complex_id) FILTER (WHERE station_complex_name IS NULL) AS unmatched_station_ids,
       round(sum(distance_mi) FILTER (WHERE distance_mi IS NOT NULL),2) AS bridge_distance_total,
       round(avg(distance_mi) FILTER (WHERE distance_mi IS NOT NULL),4) AS bridge_distance_mean
FROM j
"""
tot = con.execute(q).fetchone()
borough_rows = con.execute("""
WITH b AS (SELECT station_complex_id,try_cast(locationid AS BIGINT) locationid,try_cast(distance_mi AS DOUBLE) distance_mi FROM bridge_mta_station_taxi_zone),
j AS (SELECT b.*,s.station_complex_name,s.borough,z.zone FROM b LEFT JOIN dim_mta_station s ON b.station_complex_id=s.station_complex_id LEFT JOIN dim_taxi_zone z ON b.locationid=z.locationid)
SELECT coalesce(borough,'UNMAPPED'),count(*),count(DISTINCT station_complex_id),count(*) FILTER (WHERE station_complex_name IS NULL),round(sum(distance_mi),2),round(avg(distance_mi),4)
FROM j GROUP BY 1 ORDER BY 1
""").fetchall()
mapping_rows, station_ids, matched_rows, unmatched_rows, matched_ids, unmatched_ids, distance_total, distance_mean = tot
answer = {
  "mapping_rows": int(mapping_rows), "station_ids": int(station_ids),
  "matched_station_ids": int(matched_ids), "unmatched_station_ids": int(unmatched_ids),
  "borough_summary": [{"borough": str(b), "mapping_count": int(m), "station_count": int(sc), "missing_catalogue_count": int(mc), "distance_total": float(dt or 0), "distance_mean": float(dm or 0)} for b,m,sc,mc,dt,dm in borough_rows],
  "bridge_distance_total": float(distance_total or 0), "bridge_distance_mean": float(distance_mean or 0),
  "coverage_reconciliation_rows": int(matched_rows + unmatched_rows),
}
fingerprints = {
  "mapping_rows": {"correct": int(mapping_rows), "naive": int(matched_rows), "tol": 0, "context": "all crosswalk mappings"},
  "unmatched_station_ids": {"correct": int(unmatched_ids), "naive": 0, "tol": 0, "context": "station catalogue residual"},
  "bridge_distance_total": {"correct": float(distance_total or 0), "naive": 0.0, "tol": 0.01, "context": "available crosswalk distances"},
  "coverage_reconciliation_rows": {"correct": int(mapping_rows), "naive": int(matched_rows), "tol": 0, "context": "matched plus residual mappings"},
}
assert answer["coverage_reconciliation_rows"] == answer["mapping_rows"]
print(json.dumps({"task_id":"nyc_urban_mobility.g8f_nyc-r2-02_target","answer":answer,"fingerprints":fingerprints}, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
