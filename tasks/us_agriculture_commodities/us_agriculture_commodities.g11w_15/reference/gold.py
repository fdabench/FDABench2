import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
from pathlib import Path
import duckdb
ROOT=Path(f'{_DATA_ROOT}/us_agriculture_commodities')
def calculate():
 with duckdb.connect(str(ROOT/'output/duckdb/us_agriculture_commodities.duckdb'),read_only=True) as c:
  rows=c.execute("select stateAbbreviation,cast(d1 as double) from fact_drought_weekly_state where mapDate=? order by cast(d1 as double) desc,stateAbbreviation",['2025-03-04']).fetchall()
 vals=[r[1] for r in rows]; med=round((sorted(vals)[25]+sorted(vals)[26])/2,2)
 ans={'top_five':[{'jurisdiction':r[0],'d1_or_worse':round(r[1],2)} for r in rows[:5]],'lowest_five':[{'jurisdiction':r[0],'d1_or_worse':round(r[1],2)} for r in sorted(rows,key=lambda x:(x[1],x[0]))[:5]],'median_d1_or_worse':med,'snapshot_date':'2025-03-04','jurisdiction_count':len(rows)}
 return {'task_id':'us_agriculture_commodities.g11w_15','answer':ans,'fingerprints':{k:{'correct':v,'naive':None,'tol':0} for k,v in ans.items()}}
if __name__=='__main__': print(json.dumps(calculate(),sort_keys=True,separators=(',',':')))
