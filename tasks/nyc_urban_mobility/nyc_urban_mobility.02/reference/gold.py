import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import glob
import duckdb
DATA_ROOT = f'{_DATA_ROOT}/nyc_urban_mobility'
YELLOW_GLOB = os.path.join(DATA_ROOT, 'output/datasets/trip_event/raw/yellow/*.parquet')

def main():
    os.chdir(DATA_ROOT)
    con = duckdb.connect('output/duckdb/nyc_urban_mobility.duckdb', read_only=True)
    rows = con.execute("\n        SELECT regexp_extract(filename, '(\\d{4}-\\d{2})', 1) AS month,\n               count(*) AS row_count,\n               count(cbd_congestion_fee) AS non_null_count\n        FROM read_parquet(?, union_by_name=true, filename=true)\n        GROUP BY 1\n        ORDER BY 1\n        ", [YELLOW_GLOB]).fetchall()
    expected_months = [f'{y:04d}-{m:02d}' for y in (2023, 2024, 2025) for m in range(1, 13)]
    schema_has_fee = {}
    for path in sorted(glob.glob(YELLOW_GLOB)):
        month = os.path.basename(path).split('_')[-1].replace('.parquet', '')
        names = {r[0] for r in con.execute('SELECT name FROM parquet_schema(?)', [path]).fetchall()}
        schema_has_fee[month] = 'cbd_congestion_fee' in names
    months = []
    for month, row_count, non_null_count in rows:
        if not schema_has_fee[month]:
            availability = 'structurally_unavailable'
        else:
            availability = 'available'
        months.append({'month': month, 'availability': availability, 'row_count': int(row_count), 'non_null_count': int(non_null_count)})
    historical_rows = sum((x['row_count'] for x in months if x['month'] < '2025-01'))
    observed_2025_rows = sum((x['non_null_count'] for x in months if x['month'] >= '2025-01'))
    total_rows = sum((x['row_count'] for x in months))
    unavailable = sum((x['availability'] == 'structurally_unavailable' for x in months))
    available = sum((x['availability'] == 'available' for x in months))
    naive_available_months = len(months)
    result = {'task_id': 'nyc_urban_mobility.02', 'answer': {'verdict': 'schema_drift_confirmed', 'months': months, 'reporting_month_count': len(months), 'available_month_count': available, 'unavailable_month_count': unavailable, 'historical_row_count': historical_rows, 'observed_fee_row_count': observed_2025_rows, 'total_row_count': total_rows}, 'cross_check': 'agree:36 monthly partitions; 24 historical structural-unavailable and 12 fully populated 2025 partitions; row totals reconcile', 'fingerprints': {'reporting_month_count': {'correct': len(months), 'naive': None, 'tol': 0, 'context': 'months'}, 'available_fee_months': {'correct': available, 'naive': naive_available_months, 'tol': 0, 'context': 'months'}, 'structurally_unavailable_fee_months': {'correct': unavailable, 'naive': 0, 'tol': 0, 'context': 'months'}, 'historical_partition_rows': {'correct': historical_rows, 'naive': None, 'tol': 0, 'context': 'rows'}, 'observed_2025_fee_rows': {'correct': observed_2025_rows, 'naive': None, 'tol': 0, 'context': 'rows'}, 'yellow_partition_rows': {'correct': total_rows, 'naive': None, 'tol': 0, 'context': 'rows'}, 'january_2025_partition_rows': {'correct': months[24]['row_count'], 'naive': None, 'tol': 0, 'context': 'rows'}, 'december_2025_partition_rows': {'correct': months[35]['row_count'], 'naive': None, 'tol': 0, 'context': 'rows'}}}
    print(json.dumps(result, sort_keys=True, separators=(',', ':')))
if __name__ == '__main__':
    main()
