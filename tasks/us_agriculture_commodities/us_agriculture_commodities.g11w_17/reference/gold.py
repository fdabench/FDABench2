import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
from pathlib import Path
import duckdb
ROOT=Path(f'{_DATA_ROOT}/us_agriculture_commodities'); DB=ROOT/'output/duckdb/us_agriculture_commodities.duckdb'
def calc(comm,year,tid,mode):
 with duckdb.connect(str(DB),read_only=True) as c:
  rows=c.execute('select release_date,count(*)::int,coalesce(sum(value_numeric),0)::double from fact_wasde_balance_sheet where commodity_code=? and country_iso=\'US\' and marketing_year=? group by release_date order by release_date',[comm,year]).fetchall()
 assert rows
 first,last=rows[0],rows[-1]; ans={'latest_release_date':last[0],'release_count':len(rows)}
 if mode<2: ans.update(latest_release_rows=last[1],latest_release_total=round(last[2],2),first_release_total=round(first[2],2))
 else: ans.update(first_release_date=first[0],latest_release_total=round(last[2],2),change_from_first_release=round(last[2]-first[2],2))
 fp={k:{'correct':v,'naive':None,'tol':0} for k,v in ans.items()}; fp['latest_release_total']['naive']=round(sum(x[2] for x in rows),2)
 print(json.dumps({'task_id':tid,'answer':ans,'fingerprints':fp},sort_keys=True,separators=(',',':')))

calc('SOYBEANS',2024,'us_agriculture_commodities.g11w_17',1)
