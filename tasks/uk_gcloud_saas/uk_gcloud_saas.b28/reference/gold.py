import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import duration_reconciliation
if __name__ == "__main__":
    answer, fingerprints = duration_reconciliation("2025-Q3","2025-Q4","10",True)
    answer = {k: answer[k] for k in ['raw_rows', 'distinct_notices', 'repeated_rows', 'numeric_duration_awards', 'missing_duration_awards', 'over_horizon_awards', 'compliant_fraction', 'permitted_value_gbp', 'maximum_months']}
    print(json.dumps({"task_id": 'uk_gcloud_saas.b28', "answer": answer, "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))
