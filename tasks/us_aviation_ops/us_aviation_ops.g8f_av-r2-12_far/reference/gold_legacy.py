import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
from g8f_gold_core import compute
TASK_ID='us_aviation_ops.g8f_av-r2-12_far'; ENTITY='flight_event_bts_ontime linked to dim_airport'; PERIOD='2024 airport-linked arrival exception review'; CONTRACT='arrival_far'
if __name__=='__main__':
    answer, fingerprints=compute(ENTITY,PERIOD,CONTRACT)
    print(json.dumps({'task_id':TASK_ID,'answer':answer,'fingerprints':fingerprints},sort_keys=True,separators=(',',':')))
