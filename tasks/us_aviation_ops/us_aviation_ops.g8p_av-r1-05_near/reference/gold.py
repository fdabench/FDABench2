#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
from pathlib import Path
import duckdb
DB = f'{_DATA_ROOT}/us_aviation_ops/output/duckdb/us_aviation_ops.duckdb'
meta = json.loads((Path(__file__).resolve().parents[1] / 'task.json').read_text())
import re
title = meta['title']
ap = re.search(r'\bK[A-Z]{3}\b', title).group(0)
months = {name:i for i,name in enumerate(('January','February','March','April','May','June','July','August','September','October','November','December'),1)}
m = re.search(r'\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{4})\b', title)
period = f'{m.group(2)}-{months[m.group(1)]:02d}'
c = duckdb.connect(DB, read_only=True)
where = "airport_icao = ? AND year = 2024 AND substr(observation_datetime_utc, 1, 7) = ?"
total, blank, qualified, numeric = c.execute(f"""SELECT count(*), count(*) FILTER (WHERE hourly_visibility_miles IS NULL OR trim(hourly_visibility_miles) = ''), count(*) FILTER (WHERE NULLIF(trim(hourly_visibility_miles), '') IS NOT NULL AND try_cast(trim(hourly_visibility_miles) AS DOUBLE) IS NULL), count(*) FILTER (WHERE NULLIF(trim(hourly_visibility_miles), '') IS NOT NULL AND try_cast(regexp_extract(NULLIF(trim(hourly_visibility_miles), ''), '^([0-9]+(?:\\.[0-9]+)?)', 1) AS DOUBLE) IS NOT NULL) FROM fact_weather_hourly WHERE {where}""", [ap, period]).fetchone()
c.close()
answer = {'observation_coverage_check':bool(qualified > 0), 'missing_input_check':bool(blank > 0), 'numeric_values_usable':bool(numeric > 0), 'special_observation_count':int(qualified), 'missing_observation_count':int(blank), 'regression_status':'pass' if qualified > 0 and blank > 0 and numeric > 0 else 'fail'}
fingerprints = {'special_observation_count':{'correct':int(qualified),'naive':0,'tol':0,'context':'qualifier-bearing KLAX December rows retained'},'missing_observation_count':{'correct':int(blank),'naive':0,'tol':0,'context':'KLAX December null or blank rows preserved'},'numeric_values_usable':{'correct':bool(numeric > 0),'naive':False,'tol':0,'context':'ordinary numeric visibility readings remain usable'}}
print(json.dumps({'task_id':meta['task_id'],'answer':answer,'fingerprints':fingerprints},sort_keys=True,separators=(',',':')))
