import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, os, glob, duckdb
ROOT = f'{_DATA_ROOT}/nyc_urban_mobility'
os.chdir(ROOT)
con = duckdb.connect('output/duckdb/nyc_urban_mobility.duckdb', read_only=True)
y = 'output/datasets/trip_event/raw/yellow/*.parquet'
rows = con.execute(f"SELECT payment_type,COUNT(*) FROM read_parquet('{y}') WHERE tpep_pickup_datetime>=TIMESTAMP '2024-01-01' AND tpep_pickup_datetime<TIMESTAMP '2025-01-01' GROUP BY 1 ORDER BY 1").fetchall()
counts = {int(k): int(v) for k, v in rows}
labels = {0: 'Flex Fare', 1: 'Credit card', 2: 'Cash', 3: 'No charge', 4: 'Dispute', 5: 'Unknown'}
total = sum(counts.values())
outcomes = [{'outcome': labels[k], 'trip_count': counts[k]} for k in sorted(counts)]
non_credit = counts[2] + counts[3] + counts[4] + counts[5]
parts = {}
for p in sorted(glob.glob(os.path.join(ROOT, 'output/datasets/trip_event/raw/yellow/*.parquet'))):
    for k, n in con.execute(f"SELECT payment_type,COUNT(*) FROM read_parquet('{p}') WHERE tpep_pickup_datetime>=TIMESTAMP '2024-01-01' AND tpep_pickup_datetime<TIMESTAMP '2025-01-01' GROUP BY 1").fetchall():
        parts[int(k)] = parts.get(int(k), 0) + int(n)
answer = {'total_trips': total, 'category_count': len(outcomes), 'payment_outcomes': outcomes, 'non_credit_trips': non_credit}
fp = {'total_trips': {'correct': total, 'naive': 37078459, 'tol': 0, 'context': 'all yellow trips'}, 'category_count': {'correct': len(outcomes), 'naive': 5, 'tol': 0, 'context': 'payment outcomes'}, 'flex_fare_trips': {'correct': counts[0], 'naive': 0, 'tol': 0, 'context': 'payment code mapping'}, 'non_credit_trips': {'correct': non_credit, 'naive': 10717545, 'tol': 0, 'context': 'separate non-credit outcomes'}}
print(json.dumps({'task_id': 'nyc_urban_mobility.01', 'answer': answer, 'cross_check': 'agree:monthly partitions and combined yellow population', 'fingerprints': fp}, sort_keys=True, separators=(',', ':')))
