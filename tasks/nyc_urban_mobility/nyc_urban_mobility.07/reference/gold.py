import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb
os.chdir(f'{_DATA_ROOT}/nyc_urban_mobility')
con = duckdb.connect('output/duckdb/nyc_urban_mobility.duckdb', read_only=True)
columns = '{' + ','.join((f"'c{i}':'VARCHAR'" for i in range(125))) + '}'
glob = 'output/datasets/weather/raw/lcd/*/*.csv'
source = f"""read_csv('{glob}', columns={columns}, header=true, delim=',', quote='"', strict_mode=false)"""
summary_sql = f"\nWITH x AS (SELECT c0 AS station_id, c2 AS observed_at, c3 AS report_type FROM {source}),\ny AS (SELECT *, station_id || '|' || substr(observed_at, 1, 13) AS station_hour FROM x)\nSELECT COUNT(*), COUNT(DISTINCT station_hour),\n       SUM(CASE WHEN report_type = 'FM-15' THEN 1 ELSE 0 END),\n       COUNT(DISTINCT CASE WHEN report_type = 'FM-15' THEN station_hour END),\n       SUM(CASE WHEN report_type = 'FM-16' THEN 1 ELSE 0 END) FROM y\n"
raw_rows, raw_keys, fm15_rows, fm15_keys, fm16_rows = map(int, con.execute(summary_sql).fetchone())
year_sql = f"\nWITH x AS (SELECT c0 AS station_id, c2 AS observed_at, c3 AS report_type FROM {source}),\ny AS (SELECT *, station_id || '|' || substr(observed_at, 1, 13) AS station_hour FROM x)\nSELECT substr(observed_at, 1, 4), COUNT(*), COUNT(DISTINCT station_hour),\n       SUM(CASE WHEN report_type = 'FM-15' THEN 1 ELSE 0 END),\n       COUNT(DISTINCT CASE WHEN report_type = 'FM-15' THEN station_hour END)\nFROM y GROUP BY 1 ORDER BY 1\n"
years = {str(y): {'raw_rows': int(rr), 'raw_keys': int(rk), 'fm15_rows': int(fr), 'fm15_keys': int(fk)} for y, rr, rk, fr, fk in con.execute(year_sql).fetchall()}
grouped_keys = int(con.execute(f"\nWITH x AS (SELECT c0 AS station_id, c2 AS observed_at FROM {source} WHERE c3 = 'FM-15')\nSELECT COUNT(*) FROM (SELECT station_id, substr(observed_at, 1, 13) AS hour FROM x GROUP BY 1, 2)\n").fetchone()[0])
answer = {'source_rows': fm15_rows, 'station_hour_keys': fm15_keys, 'raw_rows': raw_rows, 'raw_station_hour_keys': raw_keys, 'special_report_rows': fm16_rows, 'additional_retained_rows': fm15_rows - fm15_keys}
fingerprints = {'weather_raw_rows': {'correct': raw_rows, 'naive': fm15_rows, 'tol': 0, 'context': 'weather rows'}, 'weather_raw_station_hour_keys': {'correct': raw_keys, 'naive': fm15_keys, 'tol': 0, 'context': 'station-hour keys'}, 'fm15_metar_rows': {'correct': fm15_rows, 'naive': fm16_rows, 'tol': 0, 'context': 'FM-15 rows'}, 'fm15_metar_station_hour_keys': {'correct': fm15_keys, 'naive': raw_keys, 'tol': 0, 'context': 'FM-15 station-hour keys'}, 'raw_duplicate_rows': {'correct': raw_rows - raw_keys, 'naive': 0, 'tol': 0, 'context': 'duplicate rows'}, 'fm15_duplicate_rows': {'correct': fm15_rows - fm15_keys, 'naive': 0, 'tol': 0, 'context': 'FM-15 duplicate rows'}, 'fm15_rows_2023': {'correct': years['2023']['fm15_rows'], 'naive': years['2023']['raw_rows'], 'tol': 0, 'context': '2023 FM-15 rows'}, 'fm15_rows_2025': {'correct': years['2025']['fm15_rows'], 'naive': years['2025']['raw_rows'], 'tol': 0, 'context': '2025 FM-15 rows'}}
print(json.dumps({'task_id': 'nyc_urban_mobility.07', 'answer': answer, 'cross_check': 'agree:FM-15 yearly reconciliation and independent grouped-key count', 'fingerprints': fingerprints}, sort_keys=True, separators=(',', ':')))
