import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb
DB=f'{_DATA_ROOT}/ofac_sanctions/output/duckdb/ofac_sanctions.duckdb'
c=duckdb.connect(DB,read_only=True)

rows=c.execute("select d.program_code,count(*) from dim_general_license d where exists(select 1 from fact_general_license_event e where e.gl_id=d.gl_id and (e.event_date <= date '2026-04-30' or e.event_date is null)) group by 1 order by 1").fetchall()
naive=c.execute("select d.program_code,count(*) from dim_general_license d join fact_general_license_event e using(gl_id) where e.event_date <= date '2026-04-30' or e.event_date is null group by 1 order by 1").fetchall()
def allocation(rs):return [{'program':p,'licenses':n,'review_minutes':n*15} for p,n in rs]
total=sum(n for _,n in rows);best=sorted(rows,key=lambda r:(-r[1],r[0]))[0]
answer={'program_workload':allocation(rows),'review_minutes':total*15,'largest_program':best[0],'largest_program_share':round(best[1]*100/total,4)}
fingerprints={'program_workload':{'correct':allocation(rows),'naive':allocation(naive),'tol':0},'review_minutes':{'correct':answer['review_minutes'],'naive':sum(n for _,n in naive)*15,'tol':0}}

c.close()
print(json.dumps({'task_id':'ofac_sanctions.26','answer':answer,'fingerprints':fingerprints},sort_keys=True))
