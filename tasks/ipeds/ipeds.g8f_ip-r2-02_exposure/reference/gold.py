#!/usr/bin/env python3
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(__file__))))
from g8f_gold_core import compute
TASK_ID='ipeds.g8f_ip-r2-02_exposure'
ENTITY={}
PERIOD='x'
CONTRACT='schema_exposure'
answer,fingerprints=compute(ENTITY,PERIOD,CONTRACT)
if 'removed_X_columns' in answer: answer['earlier_only_columns'] = answer.pop('removed_X_columns')
if 'added_recent_columns' in answer: answer['later_only_columns'] = answer.pop('added_recent_columns')
if answer.get('schema_verdict') == 'SCHEMA_DRIFT_REQUIRES_YEAR_BRANCH': answer['schema_verdict'] = 'Separate reader handling'
if answer.get('schema_verdict') == 'NO_MATERIAL_DRIFT': answer['schema_verdict'] = 'Same reader handling'
print(json.dumps({'task_id':TASK_ID,'answer':answer,'fingerprints':fingerprints},sort_keys=True,separators=(',',':'),ensure_ascii=False))
