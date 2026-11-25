import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
from g8f_gold_core import compute
TASK_ID='us_aviation_ops.g8f_av-r2-14_far'; ENTITY='fact_t100_segment reconciled with xw_airport_codes and fact_t100_segment_stub'; PERIOD='2024 endpoint reconciliation queue'; CONTRACT='t100_passenger_far'
if __name__=='__main__':
    answer, fingerprints=compute(ENTITY,PERIOD,CONTRACT)
    answer['supplemental_source_rows'] = answer.pop('blocked_source_rows')
    print(json.dumps({'task_id':TASK_ID,'answer':answer,'fingerprints':fingerprints},sort_keys=True,separators=(',',':')))
