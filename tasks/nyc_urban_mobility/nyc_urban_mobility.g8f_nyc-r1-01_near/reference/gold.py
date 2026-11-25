import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1].parent))
from g8f_gold_core import compute
TASK_ID = 'nyc_urban_mobility.g8f_nyc-r1-01_near'
answer, fingerprints = compute(2, '2024-06', 'r1_01_exposure')
answer['recorded_tip_rows'] = answer.pop('credit_card_rows')
fingerprints['recorded_tip_rows'] = fingerprints.pop('credit_card_rows')
print(json.dumps({"task_id": TASK_ID, "answer": answer, "fingerprints": fingerprints}, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
