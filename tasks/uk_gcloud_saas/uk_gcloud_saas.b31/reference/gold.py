import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import filing_reconciliation
if __name__ == "__main__":
    answer, fingerprints = filing_reconciliation("2026-10-01")
    answer = {k: answer[k] for k in ['active_matched_suppliers', 'dated_accounts', 'undated_accounts', 'overdue_suppliers', 'overdue_share_pct', 'stored_flag_overdue', 'as_of_date', 'exceptions']}
    field_renames = {'stored_flag_overdue': 'reported_overdue_companies'}
    answer = {field_renames.get(k, k): v for k, v in answer.items()}
    fingerprints = {field_renames.get(k, k): v for k, v in fingerprints.items()}
    print(json.dumps({"task_id": 'uk_gcloud_saas.b31', "answer": answer, "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))
