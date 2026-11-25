#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json,os,re
from pathlib import Path
import duckdb
os.chdir(f'{_DATA_ROOT}/us_aviation_ops')
html=Path('output/documents/data_access_policy/faa_14cfr47_registry.html').read_text()
sec=re.search(r'<h4[^>]*>§ 47\.40.*?</h4>(.*?)(?=<h4|</body>)',html,re.S)
assert sec and re.search(r'expires seven years after the last day of the month in which it is issued',re.sub('<[^>]+>',' ',sec.group(0)),re.I)
con=duckdb.connect('output/duckdb/us_aviation_ops.duckdb',read_only=True)
total,current,expired,naive=con.execute('''SELECT count(*),count(*) FILTER(WHERE expiration_date>=snapshot_date),count(*) FILTER(WHERE expiration_date<snapshot_date OR expiration_date IS NULL),count(*) FILTER(WHERE registration_date>=snapshot_date-INTERVAL '7 years') FROM dim_aircraft_registry''').fetchone()
total,current,expired,naive=map(int,(total,current,expired,naive)); assert current+expired==total
answer={'term_rule':'Month-end term basis','validity_field':'Expiration-based status','current_valid_share':round(current/total,6),'expired_share':round(expired/total,6)}
fp={'current_valid_share':{'correct':answer['current_valid_share'],'naive':round(naive/total,6),'tol':0,'context':'Recorded expiration versus rolling registration-date window'},'expired_share':{'correct':answer['expired_share'],'naive':round((total-naive)/total,6),'tol':0,'context':'Not-current complement, including undated rows'}}
print(json.dumps({'task_id':'us_aviation_ops.14','answer':answer,'cross_check':'agree:FAA §47.40 authority and expiration-date cohort calculation','fingerprints':fp},sort_keys=True,separators=(',',':')))
