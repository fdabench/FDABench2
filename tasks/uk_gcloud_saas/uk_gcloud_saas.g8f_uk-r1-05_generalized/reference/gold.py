import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import framework_reconcile

if __name__ == "__main__":
    answer, fingerprints = framework_reconcile('2018-07', '2018-12', None)
    print(json.dumps({"task_id": 'uk_gcloud_saas.g8f_uk-r1-05_generalized', "answer": answer, "fingerprints": fingerprints},sort_keys=True,separators=(",", ":")))
