import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import procurement_balance

if __name__ == "__main__":
    answer, fingerprints = procurement_balance('2024-Q1', '2024-Q4')
    print(json.dumps({"task_id": 'uk_gcloud_saas.g8f_uk-r1-03_generalized', "answer": answer, "fingerprints": fingerprints},sort_keys=True,separators=(",", ":")))
