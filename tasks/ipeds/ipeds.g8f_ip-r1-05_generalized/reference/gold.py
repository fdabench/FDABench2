#!/usr/bin/env python3
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
from g8f_gold_core import compute
TASK_ID='ipeds.g8f_ip-r1-05_generalized'
ENTITY={'levels': ['1', '12', '13', '14', '15']}
PERIOD='2024'
CONTRACT='ca_generalized'
answer,fingerprints=compute(ENTITY,PERIOD,CONTRACT)
print(json.dumps({'task_id':TASK_ID,'answer':answer,'fingerprints':fingerprints},sort_keys=True,separators=(',',':'),ensure_ascii=False))
