import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb, json
DB=f'{_DATA_ROOT}/ny_labor_market/output/duckdb/ny_labor_market.duckdb'
def main():
 c=duckdb.connect(DB,read_only=True)
 q="""select avg(value), count(value), count(*)-count(value), avg(coalesce(value,0)) from fact_empire_state_survey where indicator_code='ASFDISA' and report_month between '2018-01' and '2025-12'"""
 m,n,miss,z=c.execute(q).fetchone(); a={'published_mean':round(float(m),3),'published_months':int(n),'unavailable_months':int(miss),'diagnostic_mean':round(float(z),3)}
 print(json.dumps({'task_id':'ny_labor_market.g11r_10','answer':a,'fingerprints':{'published_mean':{'correct':a['published_mean'],'naive':a['diagnostic_mean'],'tol':.001,'context':'index points'},'published_months':{'correct':a['published_months'],'naive':int(n+miss),'tol':0,'context':'months'}},'cross_check':'Published and unavailable survey months were counted separately.'},sort_keys=True,separators=(',',':')))
if __name__=='__main__': main()
