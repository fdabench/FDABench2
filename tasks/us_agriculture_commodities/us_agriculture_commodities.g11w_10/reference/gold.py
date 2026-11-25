import os
import json, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "_shared"))
from g11w_gold_core import task_10
r = task_10()
ren = {'stored_percentage_points':'reported_reading','normalized_fraction':'normalized_reading','annual_min_percentage_points':'annual_min_reading','annual_max_percentage_points':'annual_max_reading'}
a = {ren.get(k,k):v for k,v in r['answer'].items()}
fp = {ren.get(k,k):v for k,v in r['fingerprints'].items()}
print(json.dumps({'task_id':'us_agriculture_commodities.g11w_10','answer':a,'fingerprints':fp}, sort_keys=True))
