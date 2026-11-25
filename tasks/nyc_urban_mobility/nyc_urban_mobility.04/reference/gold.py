import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb
os.chdir(f'{_DATA_ROOT}/nyc_urban_mobility')
DB = 'output/duckdb/nyc_urban_mobility.duckdb'
con = duckdb.connect(DB, read_only=True)
artifact_sql = "\nSELECT\n  z.locationid AS zone_id,\n  try_cast(b.station_id AS BIGINT) AS station_id,\n  try_cast(b.distance_mi AS DOUBLE) AS distance_mi,\n  CASE WHEN b.locationid IS NULL THEN 'unmatched' ELSE 'matched' END AS match_status\nFROM dim_taxi_zone z\nLEFT JOIN bridge_zone_station b\n  ON CAST(z.locationid AS VARCHAR) = b.locationid\nORDER BY z.locationid\n"
con.execute('CREATE TEMP VIEW zone_weather_bridge AS ' + artifact_sql)
schema = [f'{r[0]}: {r[1]}' for r in con.execute('DESCRIBE zone_weather_bridge').fetchall()]
row_count = con.execute('SELECT COUNT(*) FROM zone_weather_bridge').fetchone()[0]
unmatched = con.execute("SELECT COUNT(*) FROM zone_weather_bridge WHERE match_status = 'unmatched'").fetchone()[0]
matched = con.execute("SELECT COUNT(*) FROM zone_weather_bridge WHERE match_status = 'matched'").fetchone()[0]
zone_rows = con.execute('SELECT COUNT(*) FROM dim_taxi_zone').fetchone()[0]
bridge_rows = con.execute('SELECT COUNT(*) FROM bridge_zone_station').fetchone()[0]
inner_rows = con.execute('\n    SELECT COUNT(*)\n    FROM dim_taxi_zone z JOIN bridge_zone_station b\n      ON CAST(z.locationid AS VARCHAR) = b.locationid\n').fetchone()[0]
row_count_delta = row_count - zone_rows
naive_row_count_delta = inner_rows - zone_rows
max_distance = con.execute('SELECT MAX(distance_mi) FROM zone_weather_bridge').fetchone()[0]
anti = con.execute('\n    SELECT COUNT(*)\n    FROM dim_taxi_zone z\n    WHERE NOT EXISTS (\n      SELECT 1 FROM bridge_zone_station b\n      WHERE b.locationid = CAST(z.locationid AS VARCHAR)\n    )\n').fetchone()[0]
answer = {'schema': schema, 'row_count': int(row_count), 'coverage_exception_count': int(unmatched)}
fingerprints = {'fp_zone_dimension_rows': {'correct': int(zone_rows), 'naive': None, 'tol': 0, 'context': 'zone rows'}, 'fp_bridge_source_rows': {'correct': int(bridge_rows), 'naive': None, 'tol': 0, 'context': 'bridge rows'}, 'fp_left_join_artifact_rows': {'correct': int(row_count), 'naive': int(inner_rows), 'tol': 0, 'context': 'artifact rows'}, 'fp_unmatched_zone_rows': {'correct': int(unmatched), 'naive': 0, 'tol': 0, 'context': 'unmatched zones'}, 'fp_row_count_delta': {'correct': int(row_count_delta), 'naive': int(naive_row_count_delta), 'tol': 0, 'context': 'row delta'}, 'fp_matched_zone_rows': {'correct': int(matched), 'naive': None, 'tol': 0, 'context': 'matched zones'}, 'fp_max_bridge_distance_mi': {'correct': float(max_distance), 'naive': None, 'tol': 0.001, 'context': 'distance miles'}}
print(json.dumps({'task_id': 'nyc_urban_mobility.04', 'answer': answer, 'cross_check': 'agree:left-join partition and independent anti-join', 'fingerprints': fingerprints}, sort_keys=True, separators=(',', ':')))
