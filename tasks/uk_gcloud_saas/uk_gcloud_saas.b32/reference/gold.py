import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import duration_panel_balance
if __name__ == '__main__':
    answer, fingerprints = duration_panel_balance('2018-Q3', '2026-Q2', '10')
    field_renames = {'repeated_rows': 'record_count_difference', 'panel_duplicate_verdict': 'publication_assessment'}
    answer = {field_renames.get(k, k): v for k, v in answer.items()}
    fingerprints = {field_renames.get(k, k): v for k, v in fingerprints.items()}
    print(json.dumps({'task_id': 'uk_gcloud_saas.b32', 'answer': answer, 'fingerprints': fingerprints}, sort_keys=True, separators=(',', ':')))
