import json,sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1].parent))
from g8f_gold_core import compute
answer,fingerprints=compute(2,'2024-06','r1_07_near')
answer.pop('availability_status')
answer.pop('denominator_rule')
print(json.dumps({"task_id":'nyc_urban_mobility.g8f_nyc-r1-07_near',"answer":answer,"fingerprints":fingerprints},ensure_ascii=False,sort_keys=True,separators=(",",":")))
