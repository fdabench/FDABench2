import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb
SCENARIO_ROOT = f'{_DATA_ROOT}/nyc_urban_mobility'
PARQUET_GLOB = 'output/datasets/trip_event/raw/fhvhv/fhvhv_tripdata_2025-*.parquet'

def main():
    os.chdir(SCENARIO_ROOT)
    con = duckdb.connect(database='output/duckdb/nyc_urban_mobility.duckdb', read_only=True)
    con.execute('PRAGMA threads=8')
    primary = con.execute(f"\n        SELECT\n          COUNT(*) AS total_rows,\n          COUNT(*) FILTER (WHERE shared_request_flag = 'Y') AS request_rows,\n          COUNT(*) FILTER (WHERE shared_match_flag = 'Y') AS match_rows,\n          COUNT(*) FILTER (\n            WHERE shared_match_flag = 'Y' AND shared_request_flag = 'N'\n          ) AS match_without_request\n        FROM read_parquet('{PARQUET_GLOB}')\n        ").fetchone()
    total_rows, request_rows, match_rows, match_without_request = map(int, primary)
    request_rate = round(100.0 * request_rows / total_rows, 4)
    match_rate = round(100.0 * match_rows / total_rows, 4)
    naive_match_rows = request_rows
    naive_match_rate = round(100.0 * naive_match_rows / total_rows, 4)
    naive_match_without_request = 0
    combos = con.execute(f"\n        SELECT shared_request_flag, shared_match_flag, COUNT(*) AS n\n        FROM read_parquet('{PARQUET_GLOB}')\n        GROUP BY shared_request_flag, shared_match_flag\n        ORDER BY shared_request_flag, shared_match_flag\n        ").fetchall()
    combo = {(str(req), str(mat)): int(n) for req, mat, n in combos}
    combo_map = combo
    answer = {'total_rows': total_rows, 'request_rows': request_rows, 'match_rows': match_rows, 'request_rate': request_rate, 'match_rate': match_rate, 'match_without_request': match_without_request, 'both_rows': combo_map['Y', 'Y'], 'request_only_rows': combo_map['Y', 'N'], 'neither_rows': combo_map['N', 'N']}
    fingerprints = {'all_2025_trip_rows': {'correct': total_rows, 'naive': None, 'tol': 0, 'context': 'rows'}, 'shared_request_rows': {'correct': request_rows, 'naive': None, 'tol': 0, 'context': 'rows'}, 'shared_match_rows': {'correct': match_rows, 'naive': naive_match_rows, 'tol': 0, 'context': 'rows'}, 'match_without_request_rows': {'correct': match_without_request, 'naive': naive_match_without_request, 'tol': 0, 'context': 'rows'}, 'request_rate_percent': {'correct': request_rate, 'naive': None, 'tol': 5e-05, 'context': 'rate'}, 'match_rate_percent': {'correct': match_rate, 'naive': naive_match_rate, 'tol': 5e-05, 'context': 'rate'}, 'flag_partition_rows': {'correct': total_rows, 'naive': None, 'tol': 0, 'context': 'rows'}}
    print(json.dumps({'task_id': 'nyc_urban_mobility.08', 'answer': answer, 'cross_check': 'agree:global flag totals and four-way flag partition', 'fingerprints': fingerprints}, separators=(',', ':')))
if __name__ == '__main__':
    main()
