import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb,json
DB=f'{_DATA_ROOT}/us_agriculture_commodities/output/duckdb/us_agriculture_commodities.duckdb'
with duckdb.connect(DB,read_only=True) as c:
 q='''select line_item_id,line_item_label,min(value_numeric),max(value_numeric),arg_min(release_date,value_numeric),arg_max(release_date,value_numeric) from fact_wasde_balance_sheet where commodity_code='WHEAT' and country_iso='US' and marketing_year=2025 group by line_item_id,line_item_label order by max(value_numeric)-min(value_numeric) desc limit 1'''
 r=c.execute(q).fetchone()
a={'most_volatile_line':r[1],'low_release_date':r[4],'high_release_date':r[5],'low_value':round(r[2],2),'high_value':round(r[3],2),'range':round(r[3]-r[2],2)}
print(json.dumps({'task_id':'us_agriculture_commodities.g11w_18','answer':a,'fingerprints':{k:{'correct':v,'naive':None,'tol':0} for k,v in a.items()}},separators=(',',':')))
