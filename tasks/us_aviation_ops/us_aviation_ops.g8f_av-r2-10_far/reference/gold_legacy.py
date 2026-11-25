import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
from g8f_gold_core import compute
TASK_ID='us_aviation_ops.g8f_av-r2-10_far'; ENTITY='dim_aircraft_registry joined to dim_aircraft_model and xw_us_state_codes'; PERIOD='current FAA registry exception snapshot'; CONTRACT='speed_far'
if __name__=='__main__':
    answer, fingerprints=compute(ENTITY,PERIOD,CONTRACT)
    print(json.dumps({'task_id':TASK_ID,'answer':answer,'fingerprints':fingerprints},sort_keys=True,separators=(',',':')))
