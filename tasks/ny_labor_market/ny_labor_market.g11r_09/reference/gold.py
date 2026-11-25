import os
import sys,json
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g11w_gold_core import r09
result = r09()
result['answer']['marked_establishment_exceptions'] = result['answer'].pop('suppressed_zero_establishment_rows')
result['fingerprints']['marked_establishment_exceptions'] = result['fingerprints'].pop('suppressed_zero_establishment_rows')
print(json.dumps(dict(task_id='ny_labor_market.g11r_09',**result),sort_keys=True,separators=(',',':')))
