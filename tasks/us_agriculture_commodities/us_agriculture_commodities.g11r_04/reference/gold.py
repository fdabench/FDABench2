import os
import json,sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g11w_gold_core import task_r04
r=task_r04(); a=r['answer']; a=dict(a); a['unit']='share of planted acreage'
print(json.dumps({'task_id':'us_agriculture_commodities.g11r_04','answer':a,'fingerprints':r['fingerprints']},sort_keys=True,separators=(',',':')))
