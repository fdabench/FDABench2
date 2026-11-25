import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json,duckdb
DB=f"{_DATA_ROOT}/us_agriculture_commodities/output/duckdb/us_agriculture_commodities.duckdb"
YEAR=2025
TASK="us_agriculture_commodities.g11w_29"
def main():
 c=duckdb.connect(DB,read_only=True); r=dict(c.execute("select artificialKey,Amount from fact_farm_income_annual where State='US' and Year=? and artificialKey in ('FIAUSNTFI--P','FIAUSVPAS--P','GPAUSGPTLVAP')",[YEAR]).fetchall()); n=int(r['FIAUSNTFI--P']);p=int(r['FIAUSVPAS--P']);pay=int(r['GPAUSGPTLVAP']);gross=p+pay; a={'reporting_year':YEAR,'net_farm_income':n,'production_value':p,'direct_government_payments':pay,'gross_revenue':gross,'net_income_margin':round(n/gross,6)}; f={k:{'correct':v,'naive':None,'tol':0,'context':'ERS annual national series'} for k,v in a.items()}; f['net_income_margin']={'correct':a['net_income_margin'],'naive':round(n/p,6),'tol':1e-6,'context':'production-only denominator'};f['gross_revenue']={'correct':gross,'naive':p,'tol':0,'context':'omitting direct payments'}; return {'task_id':TASK,'answer':a,'cross_check':'DuckDB ERS annual rows queried at runtime.','fingerprints':f}
if __name__=='__main__': print(json.dumps(main(),sort_keys=True,separators=(',',':')))
