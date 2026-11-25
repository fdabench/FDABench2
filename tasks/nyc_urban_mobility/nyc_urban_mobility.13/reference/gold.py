import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb

os.chdir(f'{_DATA_ROOT}/nyc_urban_mobility')
DB = f'{_DATA_ROOT}/nyc_urban_mobility/output/duckdb/nyc_urban_mobility.duckdb'
con = duckdb.connect(DB, read_only=True)

fhv = f"read_parquet('{_DATA_ROOT}/nyc_urban_mobility/output/datasets/trip_event/raw/fhv/*2025-*.parquet', union_by_name=true, filename=true)"
hv = f"read_parquet('{_DATA_ROOT}/nyc_urban_mobility/output/datasets/trip_event/raw/fhvhv/*2025-*.parquet', union_by_name=true, filename=true)"
union_sql = f"""
SELECT pickup_datetime AS trip_timestamp,
       CAST(pulocationid AS BIGINT) AS pickup_zone,
       CAST(dolocationid AS BIGINT) AS dropoff_zone,
       'FHV'::VARCHAR AS class_label,
       regexp_extract(filename, '(\\d{{4}}-\\d{{2}})', 1) AS source_partition
FROM {fhv}
UNION ALL
SELECT pickup_datetime AS trip_timestamp,
       CAST(pulocationid AS BIGINT) AS pickup_zone,
       CAST(dolocationid AS BIGINT) AS dropoff_zone,
       'HVFHS'::VARCHAR AS class_label,
       regexp_extract(filename, '(\\d{{4}}-\\d{{2}})', 1) AS source_partition
FROM {hv}
"""

schema_rows = con.execute(f"DESCRIBE SELECT * FROM ({union_sql}) u LIMIT 0").fetchall()
schema = [f"{name}: {typ}" for name, typ, *_ in schema_rows]
assert schema == [
    'trip_timestamp: TIMESTAMP', 'pickup_zone: BIGINT', 'dropoff_zone: BIGINT',
    'class_label: VARCHAR', 'source_partition: VARCHAR'
]

stats = con.execute(f"""
SELECT count(*) AS row_count,
       count(*) FILTER (WHERE class_label='FHV') AS fhv_rows,
       count(*) FILTER (WHERE class_label='HVFHS') AS hvfhs_rows,
       count(*) FILTER (WHERE pickup_zone IS NULL OR dropoff_zone IS NULL) AS null_zone_rows,
       count(DISTINCT source_partition) AS partition_count,
       array_agg(DISTINCT class_label ORDER BY class_label) AS class_values
FROM ({union_sql}) u
""").fetchone()
row_count, fhv_rows, hvfhs_rows, null_zone_rows, partition_count, class_values = stats
class_counts = {'FHV': fhv_rows, 'HVFHS': hvfhs_rows}
assert set(class_counts) == {'FHV', 'HVFHS'}
assert row_count == sum(class_counts.values())
assert row_count == 268_637_228
assert fhv_rows == 25_047_544 and hvfhs_rows == 243_589_684

assert class_values == ['FHV', 'HVFHS']
assert partition_count == 12

direct_fhv = con.execute(f"SELECT count(*) FROM {fhv}").fetchone()[0]
direct_hv = con.execute(f"SELECT count(*) FROM {hv}").fetchone()[0]
assert direct_fhv == class_counts['FHV'] and direct_hv == class_counts['HVFHS']
assert direct_fhv + direct_hv == row_count

answer = {'schema': schema, 'row_count': row_count, 'class_values': class_values}
fingerprints = {
    'fhv_rows_2025': {'correct': int(class_counts['FHV']), 'naive': None, 'tol': 0, 'context': 'FHV rows'},
    'hvfhs_rows_2025': {'correct': int(class_counts['HVFHS']), 'naive': None, 'tol': 0, 'context': 'HVFHS rows'},
    'all_fhv_rows_2025': {'correct': int(row_count), 'naive': int(class_counts['FHV']), 'tol': 0, 'context': 'trip rows'},
    'class_label_count': {'correct': int(len(class_values)), 'naive': 1, 'tol': 0, 'context': 'class labels'},
    'missing_zone_rows': {'correct': int(null_zone_rows), 'naive': None, 'tol': 0, 'context': 'zone rows'},
    'source_partition_count': {'correct': int(partition_count), 'naive': None, 'tol': 0, 'context': 'source partitions'}
}
print(json.dumps({'task_id': 'nyc_urban_mobility.13', 'answer': answer,
                  'cross_check': 'agree:class-count sum equals union count',
                  'fingerprints': fingerprints}, sort_keys=True, separators=(',', ':')))
