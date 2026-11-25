import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, duckdb
TASK_ID = "eu_electricity_market.g8f_eu-r1-01_generalized"
DB = f"{_DATA_ROOT}/eu_electricity_market/output/duckdb/eu_electricity_market.duckdb"
def compute():
 c=duckdb.connect(DB,read_only=True)
 try:
  physical=int(c.execute("SELECT COUNT(*) FROM energycharts_es WHERE year=2024").fetchone()[0]); logical=int(c.execute("SELECT COUNT(*) FROM (SELECT ts_utc,production_type_code FROM energycharts_es WHERE year=2024 GROUP BY 1,2)").fetchone()[0])
  rows=c.execute("SELECT date_part('quarter',CAST(ts_utc AS TIMESTAMP)),production_type_code,COUNT(*),SUM(generation_mw) FROM (SELECT ts_utc,production_type_code,AVG(generation_mw) generation_mw FROM energycharts_es WHERE year=2024 GROUP BY 1,2) d WHERE production_type_code IN ('Hydro pumped storage','Hydro pumped storage consumption') GROUP BY 1,2 ORDER BY 1,2").fetchall(); by={}
  for q,t,h,m in rows: by.setdefault(int(q),{})[t]=(int(h),round(float(m),3))
  quarterly=[]
  for q in sorted(by):
   g=by[q].get('Hydro pumped storage',(0,0.0)); x=by[q].get('Hydro pumped storage consumption',(0,0.0)); quarterly.append({'quarter':q,'generation_mwh':g[1],'consumption_mwh':x[1],'net_mwh':round(g[1]+x[1],3),'consumption_hours':x[0]})
  monthly=c.execute("SELECT CAST(substr(ts_utc,6,2) AS INTEGER),production_type_code,COUNT(*),SUM(generation_mw) FROM (SELECT ts_utc,production_type_code,AVG(generation_mw) generation_mw FROM energycharts_es WHERE year=2024 GROUP BY 1,2) d WHERE production_type_code IN ('Hydro pumped storage','Hydro pumped storage consumption') GROUP BY 1,2 ORDER BY 1,2").fetchall(); old={}
  for m,t,h,v in monthly: old.setdefault((int(m)-1)//3+1,{})[t]=(int(h),round(float(v),3))
  oldr=[]
  for q in sorted(old):
   g=old[q].get('Hydro pumped storage',(0,0.0)); x=old[q].get('Hydro pumped storage consumption',(0,0.0)); oldr.append({'quarter':q,'generation_mwh':g[1],'consumption_mwh':x[1],'net_mwh':round(g[1]+x[1],3),'consumption_hours':x[0]})
  ans={'quarterly':quarterly,'physical_rows':physical,'logical_rows':logical,'consumption_total_mwh':round(sum(x['consumption_mwh'] for x in quarterly),3),'coverage_hours_total':sum(x['consumption_hours'] for x in quarterly),'duplicate_factor':round(physical/logical,3)}
  fp=lambda co,na,tol,ctx:{'correct':co,'naive':na,'tol':tol,'context':ctx}
  fps={'physical_rows':fp(physical,logical,0,'rows'),'quarterly_consumption_mwh':fp(ans['consumption_total_mwh'],round(sum(x['consumption_mwh'] for x in oldr),3),.001,'MWh'),'consumption_hours':fp(ans['coverage_hours_total'],sum(x['consumption_hours'] for x in oldr),0,'hours'),'net_mwh':fp(round(sum(x['net_mwh'] for x in quarterly),3),round(sum(x['net_mwh'] for x in oldr),3),.001,'MWh')}
  return ans,fps,{'physical_rows':physical,'logical_rows':logical,'quarters':len(quarterly)}
 finally:c.close()
if __name__=='__main__':
 a,f,d=compute(); print(json.dumps({'task_id':TASK_ID,'answer':a,'fingerprints':f,'data_checks':d},sort_keys=True,separators=(',',':')))
