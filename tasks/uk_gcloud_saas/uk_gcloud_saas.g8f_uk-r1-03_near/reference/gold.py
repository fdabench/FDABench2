import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import procurement_reconciliation
if __name__ == "__main__":
    answer, fingerprints = procurement_reconciliation("2020-Q1","2020-Q4")
    answer = {k: answer[k] for k in ['source_rows', 'panel_rows', 'matching_panel_rows', 'distinct_notices', 'repeated_rows', 'dedup_award_total_gbp', 'combined_feed_total_gbp', 'inflation_pct', 'leading_buyers']}
    field_renames = {'dedup_award_total_gbp': 'reconciled_award_total_gbp'}
    answer = {field_renames.get(k, k): v for k, v in answer.items()}
    fingerprints = {field_renames.get(k, k): v for k, v in fingerprints.items()}
    print(json.dumps({"task_id": 'uk_gcloud_saas.g8f_uk-r1-03_near', "answer": answer, "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))
