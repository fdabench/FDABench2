import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json,duckdb
DB_PATH=f"{_DATA_ROOT}/us_agriculture_commodities/output/duckdb/us_agriculture_commodities.duckdb"
TASK_ID="us_agriculture_commodities.g11w_02"
def main():
 c=duckdb.connect(DB_PATH,read_only=True)
 rows=c.execute("select reference_period_desc,value from fact_nass_annual_production where year=2024 and commodity_desc='SOYBEANS' and statisticcat_desc='PRODUCTION' and unit_desc='BU' and agg_level_desc='NATIONAL' and location_desc='US TOTAL' and domain_desc='TOTAL' and domaincat_desc='NOT SPECIFIED' order by reference_period_desc").fetchall()
 annual=[v for p,v in rows if p=='YEAR']; forecasts=[v for p,v in rows if p!='YEAR']; assert len(annual)==1
 answer={'commodity':'SOYBEANS','report_year':2024,'completed_production_bushels':int(annual[0]),'snapshot_count':len(rows)}
 print(json.dumps({'task_id':TASK_ID,'answer':answer,'cross_check':'annual snapshot selected by reference period','fingerprints':{k:{'correct':v,'naive':None,'tol':0,'context':'NASS production'} for k,v in answer.items()}},sort_keys=True))
if __name__=='__main__': main()
