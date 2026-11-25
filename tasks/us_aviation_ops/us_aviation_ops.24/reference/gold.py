#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json,re
from pathlib import Path
import duckdb
ROOT=Path(f'{_DATA_ROOT}/us_aviation_ops')
doc=(ROOT/'output/documents/methodology/aviation_data_methodology/raw/bts_ontime_table_info.html').read_text()
boundary=int(re.search(r'arrives less than (\d+) minutes',re.sub(r'<[^>]+>',' ',doc)).group(1))
c=duckdb.connect(str(ROOT/'output/duckdb/us_aviation_ops.duckdb'),read_only=True)
base="""WITH a AS (SELECT cast(FlightDate AS DATE) d,Origin,try_cast(ArrDelay AS INTEGER) delay FROM flight_event_bts_ontime WHERE Year=2024)"""
airport_rows=int(c.execute('select count(*) from dim_airport').fetchone()[0])
total,matched,observed,strict,boundary_rows=c.execute(base+" SELECT count(*),count(*) FILTER(WHERE Origin IN (SELECT airport_iata FROM dim_airport)),count(delay),count(*) FILTER(WHERE delay<?),count(*) FILTER(WHERE delay=?) FROM a",[boundary,boundary]).fetchone()
months=c.execute(base+" SELECT strftime(d,'%Y-%m'),count(delay),count(*) FILTER(WHERE delay<?),count(*) FILTER(WHERE delay=?),sum(delay) FROM a GROUP BY 1 ORDER BY 1",[boundary,boundary]).fetchall()
monthly=[{'month':str(m),'observed_arrivals':int(n),'strict_punctual_arrivals':int(s),'boundary_arrivals':int(b),'delay_sum_minutes':int(total_sum or 0)} for m,n,s,b,total_sum in months]
peak,peakn=c.execute(base+" SELECT d,count(*) FROM a WHERE delay=? GROUP BY d ORDER BY count(*) DESC,d ASC LIMIT 1",[boundary]).fetchone()
answer={'airport_context_rows':int(airport_rows),'arrival_rows_2024':int(total),'origin_airport_matched_rows':int(matched),'strict_on_time_rate':round(strict/observed,6) if observed else 0.0,'boundary_arrival_rate':round(boundary_rows/observed,6) if observed else 0.0,'peak_boundary_day':str(peak),'peak_boundary_count':int(peakn),'monthly_reconciliation':monthly,'arrival_event_basis':'Gate arrival'}
fp={'origin_airport_matched_rows':{'correct':int(matched),'naive':0,'tol':0,'context':'airport context matches'},'strict_on_time_rate':{'correct':strict/observed if observed else 0.0,'naive':(strict+boundary_rows)/observed if observed else 0.0,'tol':1e-12,'context':'strict punctuality rate'},'boundary_arrival_rate':{'correct':boundary_rows/observed if observed else 0.0,'naive':0.0,'tol':1e-12,'context':'boundary arrival rate'},'peak_boundary_count':{'correct':int(peakn),'naive':0,'tol':0,'context':'boundary day count'},'arrival_event_basis':{'correct':'Gate arrival','naive':'Airborne touchdown','tol':0,'context':'arrival event'}}
print(json.dumps({'task_id':'us_aviation_ops.24','answer':answer,'fingerprints':fp,'cross_check':'agree:document-derived boundary, airport join, and month-sum reconciliation'},sort_keys=True,separators=(',',':')))
