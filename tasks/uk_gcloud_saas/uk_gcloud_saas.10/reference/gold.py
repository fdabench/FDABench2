import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import undisclosed

if __name__ == "__main__":
    answer, fingerprints = undisclosed('2018-Q3', '2026-Q2')
    print(json.dumps({"task_id": 'uk_gcloud_saas.10', "answer": answer, "fingerprints": fingerprints},sort_keys=True,separators=(",", ":")))
