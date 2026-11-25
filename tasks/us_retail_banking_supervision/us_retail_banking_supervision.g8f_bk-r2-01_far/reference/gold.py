import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import g8f_gold_core as core

TASK_ID = 'us_retail_banking_supervision.g8f_bk-r2-01_far'
answer = core.run(TASK_ID, 'hmda_far')
answer['answer']['cutoff_basis'] = {'asset_at_or_below_applicable_rule_threshold':'Rule-based inclusion','all_scoped_institutions':'Full scoped population'}[answer['answer']['cutoff_basis']]
print(json.dumps(answer, sort_keys=True, separators=(',', ':')))
