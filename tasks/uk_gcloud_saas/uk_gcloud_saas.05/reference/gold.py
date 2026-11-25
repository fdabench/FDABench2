import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import framework_reconcile

def rename_keys(obj):
    mapping = {'exact_join_loss_pct': 'value_coverage_pct'}
    if isinstance(obj, dict): return {(mapping.get(k) or k): rename_keys(v) for k,v in obj.items()}
    if isinstance(obj, list): return [rename_keys(v) for v in obj]
    return obj

if __name__ == "__main__":
    answer, fingerprints = framework_reconcile('2012-04', '2018-12', None)
    answer, fingerprints = rename_keys(answer), rename_keys(fingerprints)
    print(json.dumps({"task_id": 'uk_gcloud_saas.05', "answer": answer, "fingerprints": fingerprints},sort_keys=True,separators=(",", ":")))
