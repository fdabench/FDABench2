import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1].parent))
from g8f_gold_core import compute

answer, fingerprints = compute("all", "2025-03", "r3_12_exposure")
for row in answer['providers']:
    row['monthly_share'] = row.pop('annual_share')
answer['mapping_rule'] = 'all observed groups'
print(json.dumps({"task_id": "nyc_urban_mobility.g8f_nyc-r1-12_near",
                  "answer": answer, "fingerprints": fingerprints},
                 ensure_ascii=False, sort_keys=True, separators=(",", ":")))
