import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json,duckdb
DB=f'{_DATA_ROOT}/us_agriculture_commodities/output/duckdb/us_agriculture_commodities.duckdb'
with duckdb.connect(DB,read_only=True) as c:
 r=c.execute("select count(distinct release_date),count(*) from fact_wasde_balance_sheet where commodity_code='CORN' and country_iso='US' and marketing_year=2025").fetchone(); k=c.execute("select count(*) from (select commodity_code,country_iso,marketing_year,line_item_id from fact_wasde_balance_sheet where commodity_code='CORN' and country_iso='US' and marketing_year=2025 group by 1,2,3,4 having count(*)>1)").fetchone()[0]; a={'release_count':r[0],'row_count':r[1],'combination_review_count':k}
 print(json.dumps({'task_id':'us_agriculture_commodities.g11r_12','answer':a,'fingerprints':{x:{'correct':v,'naive':None,'tol':0} for x,v in a.items()}},separators=(',',':')))
