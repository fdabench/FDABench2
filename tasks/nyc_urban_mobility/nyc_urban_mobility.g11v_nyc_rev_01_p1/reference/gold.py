import json

import duckdb

from sources import src

path = src('datasets/trip_event/raw/yellow/yellow_tripdata_2024-06.parquet', scenario='nyc_urban_mobility')
with duckdb.connect() as connection:
    columns = connection.execute(
        'DESCRIBE SELECT * FROM read_parquet(?)', [path]
    ).fetchall()
    present = 'cbd_congestion_fee' in {column[0] for column in columns}
    fee_expression = 'cbd_congestion_fee' if present else 'CAST(NULL AS DOUBLE)'
    trip_rows, observed_rows, fee_sum = connection.execute(
        f'SELECT count(*), count({fee_expression}), sum({fee_expression}) '
        'FROM read_parquet(?) WHERE VendorID = ?', [path, 2]
    ).fetchone()

answer = {
    'availability': 'populated' if present else 'structurally_unavailable',
    'trip_rows': int(trip_rows),
    'observed_fee_rows': int(observed_rows),
    'fee_sum_usd': round(float(fee_sum), 2) if fee_sum is not None else None,
}
_M = {'structurally_unavailable': 'Not available in this delivery', 'populated': 'Reported'}
answer['availability'] = _M.get(answer['availability'], answer['availability'])
fingerprints = {
    'availability': {'correct': answer['availability'], 'naive': 'Reported', 'tol': 0, 'context': 'schema'},
    'observed_fee_rows': {'correct': answer['observed_fee_rows'], 'naive': answer['trip_rows'], 'tol': 0, 'context': 'coverage'},
}
print(json.dumps({'task_id': 'nyc_urban_mobility.g11v_nyc_rev_01_p1', 'answer': answer, 'fingerprints': fingerprints},
                 sort_keys=True, separators=(',', ':')))
