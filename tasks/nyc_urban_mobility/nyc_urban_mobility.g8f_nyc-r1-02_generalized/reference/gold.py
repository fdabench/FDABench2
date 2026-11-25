import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1].parent))
from g8f_gold_core import compute
TASK_ID = 'nyc_urban_mobility.g8f_nyc-r1-02_generalized'
ENTITY = 95
PERIOD = '2025-03'
CONTRACT = 'r1_02_generalized'
answer, fingerprints = compute(ENTITY, PERIOD, CONTRACT)
rows = answer['trip_type_breakdown']
by_type = {r['trip_type']: int(r['trip_count']) for r in rows}
answer.update({
    'category_count': len(rows),
    'total_trip_rows': sum(by_type.values()),
    'nonnull_trip_type_rows': sum(v for k, v in by_type.items() if k != 'missing'),
    'missing_trip_type_rows': by_type.get('missing', 0),
    'street_hail_rows': by_type.get('1', 0),
    'dispatch_rows': by_type.get('2', 0),
})
fingerprints.update({
    'category_count': {'correct': len(rows), 'naive': 2, 'tol': 0, 'context': 'trip-type categories'},
    'total_trip_rows': {'correct': sum(by_type.values()), 'naive': by_type.get('1', 0), 'tol': 0, 'context': 'pickup-zone rows'},
    'nonnull_trip_type_rows': {'correct': sum(v for k, v in by_type.items() if k != 'missing'), 'naive': sum(by_type.values()), 'tol': 0, 'context': 'non-missing trip types'},
    'missing_trip_type_rows': {'correct': by_type.get('missing', 0), 'naive': 0, 'tol': 0, 'context': 'missing trip types'},
})
print(json.dumps({'task_id': TASK_ID, 'answer': answer, 'fingerprints': fingerprints}, ensure_ascii=False, separators=(',', ':')))
