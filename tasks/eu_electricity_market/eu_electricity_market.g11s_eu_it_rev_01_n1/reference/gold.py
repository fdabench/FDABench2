import json
import os
import sys
from pathlib import Path

os.environ.setdefault('DATA_SPACE', 'eu_electricity_market')
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "_shared"))
from g11v_gold_core import compute_it_pilot2

result = compute_it_pilot2('N1')
print(json.dumps({'task_id': 'eu_electricity_market.g11s_eu_it_rev_01_n1', 'answer': result['answer'],
                  'fingerprints': result['fingerprints']},
                 sort_keys=True, separators=(',', ':')))
