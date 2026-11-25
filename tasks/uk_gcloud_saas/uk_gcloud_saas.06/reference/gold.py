import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import eligibility

if __name__ == "__main__":
    answer, fingerprints = eligibility()
    print(json.dumps({"task_id": 'uk_gcloud_saas.06', "answer": answer, "fingerprints": fingerprints},sort_keys=True,separators=(",", ":")))
