#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, re
from pathlib import Path
import duckdb
DB = f'{_DATA_ROOT}/us_aviation_ops/output/duckdb/us_aviation_ops.duckdb'
meta = json.loads((Path(__file__).resolve().parents[1] / 'task.json').read_text())
title = meta['title']; entity = 'DL' if 'Delta' in title else re.search(r'\b([A-Z]{2})\b', title).group(1)
m = re.search(r'\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{4})\b', title)
months = {name:i for i,name in enumerate(('January','February','March','April','May','June','July','August','September','October','November','December'),1)}
year, month = int(m.group(2)), months[m.group(1)]
c = duckdb.connect(DB, read_only=True)
where = "Reporting_Airline = ? AND Year = ? AND try_cast(Month AS INTEGER) = ? AND Diverted = '1.00'"
div, final, ordinary, mean_final, mean_dep = c.execute(f"""
SELECT count(*), count(try_cast(DivArrDelay AS DOUBLE)), count(try_cast(ArrDelay AS DOUBLE)),
       avg(try_cast(DivArrDelay AS DOUBLE)), avg(try_cast(DepDelay AS DOUBLE))
FROM flight_event_bts_ontime WHERE {where}
""", [entity, year, month]).fetchone()
c.close()
answer = {'diverted_flights':int(div), 'final_arrival_delay_available':int(final), 'ordinary_arrival_delay_available':int(ordinary), 'mean_final_arrival_delay':round(float(mean_final),2), 'mean_signed_departure_delay':round(float(mean_dep),2), 'arrival_concept':'Final arrival delay'}
fingerprints = {'diverted_flights':{'correct':int(div),'naive':int(ordinary),'tol':0,'context':'diversion-marked flight population'},'final_arrival_delay_available':{'correct':int(final),'naive':int(ordinary),'tol':0,'context':'DivArrDelay versus ordinary arrival on diverted rows'},'ordinary_arrival_delay_available':{'correct':int(ordinary),'naive':int(div),'tol':0,'context':'ordinary arrival availability on the same diverted cohort'},'mean_final_arrival_delay':{'correct':float(mean_final),'naive':float(mean_dep),'tol':1e-6,'context':'final-arrival delay mean versus clamped departure delay'},'mean_signed_departure_delay':{'correct':float(mean_dep),'naive':float(mean_final),'tol':1e-6,'context':'signed departure-delay mean'},'arrival_concept':{'correct':'Final arrival delay','naive':'Ordinary arrival delay','tol':0,'context':'diverted-flight final-arrival measure'}}
print(json.dumps({'task_id':meta['task_id'],'answer':answer,'fingerprints':fingerprints},sort_keys=True,separators=(',',':')))
