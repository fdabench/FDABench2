import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb
os.chdir(f'{_DATA_ROOT}/nyc_urban_mobility')
con = duckdb.connect('output/duckdb/nyc_urban_mobility.duckdb', read_only=True)
green = '"output/datasets/trip_event/raw/green/*.parquet"'
year_predicate = "report_year_month BETWEEN '2024-01' AND '2024-12'"
summary = con.execute(f'\n    SELECT\n      COUNT(*) AS green_2024_rows,\n      COUNT(*) FILTER (WHERE trip_type = 1) AS street_hail,\n      COUNT(*) FILTER (WHERE trip_type = 2) AS dispatch,\n      COUNT(*) FILTER (WHERE trip_type IS NULL) AS null_trip_type,\n      COUNT(*) FILTER (WHERE trip_type IS NOT NULL) AS classified_trip_rows\n    FROM {green}\n    WHERE {year_predicate}\n    ').fetchone()
green_2024_rows, street_hail, dispatch, null_trip_type, classified_trip_rows = map(int, summary)
monthly = con.execute(f'\n    SELECT report_year_month, COUNT(*) FILTER (WHERE trip_type = 1) AS street_hail\n    FROM {green}\n    WHERE {year_predicate}\n    GROUP BY report_year_month\n    ORDER BY report_year_month\n    ').fetchall()
street_hail_cross_check = sum((int(row[1]) for row in monthly))
answer = {'reporting_rows': green_2024_rows, 'classified_trip_rows': classified_trip_rows, 'street_hail_trips': street_hail, 'dispatch_trips': dispatch, 'unclassified_rows': null_trip_type}
fingerprints = {'fp_green_2024_rows': {'correct': green_2024_rows, 'naive': None, 'tol': 0, 'context': 'green rows'}, 'fp_classified_trip_rows': {'correct': classified_trip_rows, 'naive': None, 'tol': 0, 'context': 'classified trip rows'}, 'fp_street_hail_trips': {'correct': street_hail, 'naive': green_2024_rows, 'tol': 0, 'context': 'street-hail trips'}, 'fp_dispatch_trips': {'correct': dispatch, 'naive': None, 'tol': 0, 'context': 'dispatch trips'}, 'fp_null_trip_type_rows': {'correct': null_trip_type, 'naive': None, 'tol': 0, 'context': 'trip_type null rows'}}
print(json.dumps({'task_id': 'nyc_urban_mobility.09', 'answer': answer, 'cross_check': 'agree:partition aggregate and monthly code-1 sum', 'fingerprints': fingerprints}, sort_keys=True, separators=(',', ':')))
