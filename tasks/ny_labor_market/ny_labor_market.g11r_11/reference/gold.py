import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb,json
DB=f'{_DATA_ROOT}/ny_labor_market/output/duckdb/ny_labor_market.duckdb'
def main():
 c=duckdb.connect(DB,read_only=True)
 r=c.execute("select indicator_code,count(*) total,count(value) published,count(*)-count(value) missing,avg(value),avg(coalesce(value,0)) from fact_empire_state_survey group by indicator_code order by published asc, indicator_code asc limit 1").fetchone()
 code,total,pub,miss,avg,z=r; a={'indicator_code':code,'total_rows':int(total),'published_readings':int(pub),'unavailable_periods':int(miss),'published_average':round(float(avg),3)}
 print(json.dumps({'task_id':'ny_labor_market.g11r_11','answer':a,'fingerprints':{'published_average':{'correct':a['published_average'],'naive':round(float(z),3),'tol':.001,'context':'index points'}},'cross_check':'Coverage audit compared numeric readings with unavailable periods.'},sort_keys=True,separators=(',',':')))
if __name__=='__main__': main()
