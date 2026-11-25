import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb
from pathlib import Path
ROOT=Path(f'{_DATA_ROOT}/us_automotive_quality_supply_chain')
def con(): return duckdb.connect(str(ROOT/'output/duckdb/us_automotive_quality_supply_chain.duckdb'),read_only=True)
def package(ans,naive,units):
 ans={k:(round(v,3) if isinstance(v,float) else v) for k,v in ans.items()}; naive={k:(round(v,3) if isinstance(v,float) else v) for k,v in naive.items()}
 fp={k:{'correct':ans[k],'naive':naive[k],'tol':0.001,'context':units[k]} for k in ans if ans[k]!=naive[k]}
 assert len(fp)>=1 and all((abs(v['correct']-v['naive'])>3*v['tol']) if isinstance(v['correct'],(int,float)) else v['correct']!=v['naive'] for v in fp.values())
 return {'answer':ans,'fingerprints':fp}
def fuel_target(v):
 c=con(); yr='2012' if v==1 else '2013'; cols='try_cast(range_miles as double)' if v==1 else 'try_cast(battery_capacity_kwh as double),try_cast(charge_time_240v as double)'; r=c.execute(f"select {cols} from fact_fuel_economy_vehicle where model_year=?",[yr]).fetchall(); c.close(); n=len(r)
 if v==1:
  vals=[x[0] for x in r]; valid=[x for x in vals if x>0]; ans={'vehicle_records':n,'unavailable_ranges':sum(x==0 for x in vals),'average_available_range':sum(valid)/len(valid),'available_range_pct':100*len(valid)/n}; naive={'vehicle_records':n,'unavailable_ranges':0,'average_available_range':sum(vals)/n,'available_range_pct':100}; units={'vehicle_records':'rows','unavailable_ranges':'rows','average_available_range':'miles','available_range_pct':'percent'}
 else:
  b=[x[0] for x in r if x[0]>0]; ch=[x[1] for x in r if x[1]>0]; ans={'vehicle_records':n,'battery_published_records':len(b),'average_battery_capacity':sum(b)/len(b),'average_charge_time':sum(ch)/len(ch)}; naive={'vehicle_records':n,'battery_published_records':n,'average_battery_capacity':sum(x[0] for x in r)/n,'average_charge_time':sum(x[1] for x in r)/n}; units={'vehicle_records':'rows','battery_published_records':'rows','average_battery_capacity':'kWh','average_charge_time':'hours'}
 return package(ans,naive,units)
def bridge_target(v):
 specs=[('BMW','2006'),('NISSAN','2010'),('BMW','2007'),('FREIGHTLINER','2008')]; make,yr=specs[v-1]; c=con(); r=c.execute('select nhtsa_campaign_number,tc_recall_number,try_cast(nhtsa_units as bigint),try_cast(tc_units as bigint) from bridge_recall_crossjurisdiction where upper(trim(make))=? and model_year=?',[make,yr]).fetchall(); c.close(); us={};ca={}
 for u,cc,nu,cu in r: us[u]=nu; ca[cc]=cu
 ans={'linked_rows':len(r),'us_campaigns':len(us),'canadian_campaigns':len(ca),'us_affected_units':sum(us.values()),'canadian_affected_units':sum(ca.values())}; naive={'linked_rows':len(r),'us_campaigns':len({x[0] for x in r}),'canadian_campaigns':len({x[1] for x in r}),'us_affected_units':sum(x[2] for x in r),'canadian_affected_units':sum(x[3] for x in r)}; return package(ans,naive,{'linked_rows':'rows','us_campaigns':'campaigns','canadian_campaigns':'campaigns','us_affected_units':'vehicles','canadian_affected_units':'vehicles'})
def make_target(v):
 cond="model_year='2020'" if v==2020 else ("model_year='2021'" if v==2021 else ("model_year='2019'" if v==2019 else "model_year='2022'")); c=con(); q=f'''select f.make,dm.make_name from fact_recall_campaign f left join dim_make dm on upper(trim(f.make))=upper(trim(dm.make_name)) where {cond}'''; r=c.execute(q).fetchall(); c.close(); n=len(r); m=sum(x[1] is not None for x in r); ans={'source_rows':n,'matched_rows':m,'unmatched_rows':n-m,'observed_makes':len({str(x[0]).strip().upper() for x in r}),'matched_share_pct':100*m/n}; naive={'source_rows':n,'matched_rows':m,'unmatched_rows':0,'observed_makes':len({x[1] for x in r if x[1] is not None}),'matched_share_pct':100}; return package(ans,naive,{'source_rows':'rows','matched_rows':'rows','unmatched_rows':'rows','observed_makes':'makes','matched_share_pct':'percent'})
