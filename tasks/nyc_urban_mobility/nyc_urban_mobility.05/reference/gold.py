import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb
os.chdir(f'{_DATA_ROOT}/nyc_urban_mobility')
DB = 'output/duckdb/nyc_urban_mobility.duckdb'
con = duckdb.connect(DB, read_only=True)
fact = '"output/datasets/transit_baseline/raw/mta_subway/*.csv"'
q = f'\nWITH f AS (\n    SELECT CAST(station_complex_id AS VARCHAR) AS station_id\n    FROM {fact}\n), j AS (\n    SELECT f.station_id, d.station_complex_id AS dim_station_id\n    FROM f\n    LEFT JOIN dim_mta_station d\n      ON f.station_id = CAST(d.station_complex_id AS VARCHAR)\n)\nSELECT\n    COUNT(*) AS fact_rows,\n    COUNT(DISTINCT station_id) AS fact_station_ids,\n    COUNT(*) FILTER (WHERE dim_station_id IS NOT NULL) AS matched_rows,\n    COUNT(*) FILTER (WHERE dim_station_id IS NULL) AS unmatched_rows,\n    COUNT(DISTINCT station_id) FILTER (WHERE dim_station_id IS NULL) AS unmatched_station_ids\nFROM j\n'
fact_rows, fact_station_ids, matched_rows, unmatched_rows, unmatched_station_ids = con.execute(q).fetchone()
dim_rows, dim_station_ids = con.execute('SELECT COUNT(*), COUNT(DISTINCT CAST(station_complex_id AS VARCHAR)) FROM dim_mta_station').fetchone()
unmatched_share = round(unmatched_rows / fact_rows * 100.0, 4)
coverage_reconciliation = matched_rows + unmatched_rows
coverage_verdict = 'Reference incomplete' if unmatched_station_ids > 0 else 'Reference complete'
naive_inner_rows, naive_unmatched_rows = con.execute(f'\n    SELECT\n      COUNT(*) FILTER (WHERE d.station_complex_id IS NOT NULL),\n      COUNT(*) FILTER (WHERE d.station_complex_id IS NULL)\n    FROM {fact} f\n    JOIN dim_mta_station d\n      ON CAST(f.station_complex_id AS VARCHAR) = CAST(d.station_complex_id AS VARCHAR)\n').fetchone()
naive_unmatched_share = round(naive_unmatched_rows / fact_rows * 100.0, 4)
answer = {'fact_rows': int(fact_rows), 'fact_station_ids': int(fact_station_ids), 'matched_rows': int(matched_rows), 'unmatched_rows': int(unmatched_rows), 'unmatched_station_ids': int(unmatched_station_ids), 'unmatched_share': float(unmatched_share), 'dimension_rows': int(dim_rows), 'dimension_station_ids': int(dim_station_ids), 'coverage_verdict': coverage_verdict}
fingerprints = {'fp_fact_rows': {'correct': int(fact_rows), 'naive': None, 'tol': 0, 'context': 'rows'}, 'fp_fact_station_ids': {'correct': int(fact_station_ids), 'naive': None, 'tol': 0, 'context': 'station IDs'}, 'fp_matched_rows': {'correct': int(matched_rows), 'naive': None, 'tol': 0, 'context': 'matched rows'}, 'fp_unmatched_rows': {'correct': int(unmatched_rows), 'naive': int(naive_unmatched_rows), 'tol': 0, 'context': 'unmatched rows'}, 'fp_unmatched_station_ids': {'correct': int(unmatched_station_ids), 'naive': 0, 'tol': 0, 'context': 'unmatched station IDs'}, 'fp_unmatched_share_percent': {'correct': float(unmatched_share), 'naive': float(naive_unmatched_share), 'tol': 0.0001, 'context': 'percent'}, 'fp_coverage_reconciliation_rows': {'correct': int(coverage_reconciliation), 'naive': int(matched_rows), 'tol': 0, 'context': 'rows'}, 'fp_dim_station_ids': {'correct': int(dim_station_ids), 'naive': None, 'tol': 0, 'context': 'dimension station IDs'}}
print(json.dumps({'task_id': 'nyc_urban_mobility.05', 'answer': answer, 'cross_check': 'agree:left-join row partition and dimension key count', 'fingerprints': fingerprints}, sort_keys=True, separators=(',', ':')))
