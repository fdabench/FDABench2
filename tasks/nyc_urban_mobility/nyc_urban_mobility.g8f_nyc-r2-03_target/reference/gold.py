import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, os, sys
from pathlib import Path
import duckdb

ROOT = Path(__file__).resolve().parents[1].parent
SCENARIO = f"{_DATA_ROOT}/nyc_urban_mobility"
sys.path.insert(0, str(ROOT))

old = os.getcwd(); os.chdir(SCENARIO)
try:
    con = duckdb.connect("output/duckdb/nyc_urban_mobility.duckdb", read_only=True)
    rel = "read_csv_auto('output/datasets/transit_baseline/raw/mta_subway/2024-01.csv')"
    q = f"""WITH x AS (
      SELECT *, row_number() OVER (
        PARTITION BY station_complex_id, date_trunc('hour', transit_timestamp)
        ORDER BY station_complex, latitude, longitude) rn FROM {rel}
    ), d AS (SELECT * FROM x WHERE rn=1), j AS (
      SELECT d.*, coalesce(m.borough,'Unknown') borough,
             CASE WHEN dayofweek(transit_timestamp) IN (0,6) THEN 'weekend' ELSE 'weekday' END day_type
      FROM d LEFT JOIN dim_mta_station m USING (station_complex_id)
    ), by_borough AS (
      SELECT borough, day_type, count(*) station_hour_rows,
             round(sum(ridership),2) ridership_total,
             round(sum(transfers),2) transfers_total,
             count(DISTINCT station_complex_id) station_count
      FROM j GROUP BY 1,2 ORDER BY 1,2
    ), stations AS (
      SELECT station_complex_id, max(station_complex) station_complex,
             max(borough) borough, count(*) retained_hours,
             round(sum(ridership),2) ridership_total,
             round(sum(transfers),2) transfers_total
      FROM j GROUP BY 1
    ), profile AS (
      SELECT count(*) raw_rows,
             count(DISTINCT station_complex_id || '|' || date_trunc('hour',transit_timestamp)) station_hour_keys,
             sum(ridership) raw_ridership, sum(transfers) raw_transfers
      FROM {rel}
    )
    SELECT * FROM profile"""
    raw_rows, keys, raw_rid, raw_trans = con.execute(q).fetchone()
    by = [{"borough": str(b), "day_type": str(day), "station_hour_rows": int(n),
           "ridership_total": float(r), "transfers_total": float(t), "station_count": int(sc)}
          for b, day, n, r, t, sc in con.execute("""WITH x AS (
            SELECT *, row_number() OVER (PARTITION BY station_complex_id,date_trunc('hour',transit_timestamp)
              ORDER BY station_complex,latitude,longitude) rn FROM read_csv_auto('output/datasets/transit_baseline/raw/mta_subway/2024-01.csv')),
            d AS (SELECT * FROM x WHERE rn=1), j AS (SELECT d.*,coalesce(m.borough,'Unknown') borough,
              CASE WHEN dayofweek(transit_timestamp) IN (0,6) THEN 'weekend' ELSE 'weekday' END day_type
              FROM d LEFT JOIN dim_mta_station m USING(station_complex_id))
            SELECT borough,day_type,count(*),round(sum(ridership),2),round(sum(transfers),2),count(DISTINCT station_complex_id)
            FROM j GROUP BY 1,2 ORDER BY 1,2""").fetchall()]
    top = [{"station_complex_id": str(sid), "station_complex": str(name), "borough": str(b),
            "retained_hours": int(h), "ridership_total": float(r), "transfers_total": float(t)}
           for sid, name, b, h, r, t in con.execute("""WITH x AS (
             SELECT *,row_number() OVER(PARTITION BY station_complex_id,date_trunc('hour',transit_timestamp)
               ORDER BY station_complex,latitude,longitude) rn FROM read_csv_auto('output/datasets/transit_baseline/raw/mta_subway/2024-01.csv')),
             d AS (SELECT * FROM x WHERE rn=1)
             SELECT station_complex_id,max(station_complex),max(m.borough),count(*),round(sum(ridership),2),round(sum(transfers),2)
             FROM d LEFT JOIN dim_mta_station m USING(station_complex_id)
             GROUP BY station_complex_id ORDER BY sum(ridership) DESC,station_complex_id LIMIT 5""").fetchall()]
    dedup_rid, dedup_trans = con.execute("""WITH x AS (
      SELECT *,row_number() OVER(PARTITION BY station_complex_id,date_trunc('hour',transit_timestamp)
      ORDER BY station_complex,latitude,longitude) rn FROM read_csv_auto('output/datasets/transit_baseline/raw/mta_subway/2024-01.csv'))
      SELECT sum(ridership),sum(transfers) FROM x WHERE rn=1""").fetchone()
    dup = int(raw_rows - keys)
    answer = {"borough_day": by, "top_stations": top, "raw_rows": int(raw_rows),
              "observation_keys": int(keys), "review_extra_rows": dup,
              "reconciled_station_count": int(con.execute("""WITH x AS (
                SELECT row_number() OVER(PARTITION BY station_complex_id,date_trunc('hour',transit_timestamp)
                ORDER BY station_complex,latitude,longitude) rn,station_complex_id
                FROM read_csv_auto('output/datasets/transit_baseline/raw/mta_subway/2024-01.csv'))
                SELECT count(DISTINCT station_complex_id) FROM x WHERE rn=1""").fetchone()[0]),
              "reconciled_ridership_total": round(float(dedup_rid),2),
              "reconciled_transfers_total": round(float(dedup_trans),2),
              "dedup_method": "sorted_first_station_coords"}
    fingerprints = {"review_extra_rows": {"correct": dup, "naive": 0, "tol": 0, "context": "station-hour extras"},
                    "reconciled_ridership_total": {"correct": answer["reconciled_ridership_total"], "naive": round(float(raw_rid),2), "tol": .01, "context": "deduplicated ridership"},
                    "reconciled_station_count": {"correct": answer["reconciled_station_count"], "naive": 1, "tol": 0, "context": "station dimension groups"}}
    print(json.dumps({"task_id":"nyc_urban_mobility.g8f_nyc-r2-03_target","answer":answer,"fingerprints":fingerprints}, ensure_ascii=False,sort_keys=True,separators=(",",":")))
finally:
    try: con.close()
    except Exception: pass
    os.chdir(old)
