import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import rebuild_framework_reconcile
if __name__ == '__main__':
    answer, fingerprints = rebuild_framework_reconcile('2017-07', '2017-09', None)
    answer['join_recommendation'] = 'Preserve historical labels with a traceability map'
    
if isinstance(answer, dict) and 'exact_join_loss_pct' in answer: answer['carryover_gap_pct'] = answer.pop('exact_join_loss_pct')
if isinstance(fingerprints, dict) and 'exact_join_loss_pct' in fingerprints: fingerprints['carryover_gap_pct'] = fingerprints.pop('exact_join_loss_pct')
print(json.dumps({'task_id': 'uk_gcloud_saas.g8f_uk-r1-05_near', 'answer': answer, 'fingerprints': fingerprints}, sort_keys=True, separators=(',', ':')))
