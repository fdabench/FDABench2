import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1].parent))
from g8f_gold_core import compute
TASK_ID = 'nyc_urban_mobility.g8f_nyc-r1-05_generalized'
answer, fingerprints = compute(1, '2025-03', 'r1_05_exposure')
answer.pop('zero_is_flex_fare', None)
for row in answer['payment_type_breakdown']:
    row.pop('amount_mean', None)
answer['category_count'] = len(answer['payment_type_breakdown'])
fingerprints['category_count'] = {'correct': answer['category_count'], 'naive': 1, 'tol': 0, 'context': 'payment categories'}
print(json.dumps({"task_id": TASK_ID, "answer": answer, "fingerprints": fingerprints}, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
