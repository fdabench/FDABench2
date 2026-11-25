import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json,duckdb
DB=f'{_DATA_ROOT}/us_agriculture_commodities/output/duckdb/us_agriculture_commodities.duckdb'
with duckdb.connect(DB,read_only=True) as c:
 r=c.execute("select avg(cast(d1 as double)),avg(cast(d2 as double)) from fact_drought_weekly_state where mapDate='2025-01-07'").fetchone(); a={'snapshot_date':'2025-01-07','jurisdiction_count':c.execute("select count(*) from fact_drought_weekly_state where mapDate='2025-01-07'").fetchone()[0],'average_d1_or_worse':round(r[0],2),'average_d2_or_worse':round(r[1],2)}
 print(json.dumps({'task_id':'us_agriculture_commodities.g11r_11','answer':a,'fingerprints':{k:{'correct':v,'naive':None,'tol':0} for k,v in a.items()}},separators=(',',':')))
