import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
from pathlib import Path
import duckdb
ROOT=Path(f'{_DATA_ROOT}/us_agriculture_commodities')
DATE='2025-01-07'
def calculate():
 with duckdb.connect(str(ROOT/'output/duckdb/us_agriculture_commodities.duckdb'),read_only=True) as c:
  rows=c.execute("select stateAbbreviation, cast(d1 as double), cast(d2 as double), cast(d4 as double) from fact_drought_weekly_state where mapDate=?",[DATE]).fetchall()
 assert len(rows)==52 and len({r[0] for r in rows})==52
 av=[round(sum(r[i] for r in rows)/len(rows),2) for i in (1,2,3)]
 peak=round(max(r[1] for r in rows),2)
 ans={'jurisdiction_count':len(rows),'snapshot_date':DATE,'average_level_one_share':av[0],'average_level_two_share':av[1],'average_level_four_share':av[2],'peak_level_one_share':peak}
 naive={'average_level_one_share':round(sum(r[1]+r[2]+float(0) for r in rows)/len(rows),2)}
 fp={k:{'correct':v,'naive':None,'tol':0} for k,v in ans.items()}
 fp['average_level_one_share']['naive']=naive['average_level_one_share']
 return {'task_id':'us_agriculture_commodities.g11w_13','answer':ans,'fingerprints':fp}
if __name__=='__main__': print(json.dumps(calculate(),sort_keys=True,separators=(',',':')))
