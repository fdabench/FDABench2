import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import procurement_balance

def rename_keys(obj):
    mapping = {'repeated_rows': 'adjustment_observation_count', 'repeated_notice_ids': 'adjustment_notice_ids'}
    if isinstance(obj, dict): return {(mapping.get(k) or k): rename_keys(v) for k,v in obj.items()}
    if isinstance(obj, list): return [rename_keys(v) for v in obj]
    return obj

if __name__ == "__main__":
    answer, fingerprints = procurement_balance('2022-Q1', '2022-Q4')
    answer, fingerprints = rename_keys(answer), rename_keys(fingerprints)
    print(json.dumps({"task_id": 'uk_gcloud_saas.03', "answer": answer, "fingerprints": fingerprints},sort_keys=True,separators=(",", ":")))
