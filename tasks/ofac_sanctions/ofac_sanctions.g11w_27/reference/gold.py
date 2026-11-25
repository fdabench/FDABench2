import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb
DB=f'{_DATA_ROOT}/ofac_sanctions/output/duckdb/ofac_sanctions.duckdb'
c=duckdb.connect(DB,read_only=True)

rows=c.execute("select d.gl_id,d.short_title,d.pdf_path,d.program_code from dim_general_license d where nullif(trim(d.pdf_path),'') is not null and exists(select 1 from fact_general_license_event e where e.gl_id=d.gl_id and e.event_date <= date '2026-07-31') order by d.gl_id").fetchall()
naive=c.execute("select count(*) from dim_general_license d join fact_general_license_event e using(gl_id) where nullif(trim(d.pdf_path),'') is not null and e.event_date <= date '2026-07-31'").fetchone()[0]
programs={}
for g,t,p,program in rows:programs[program]=programs.get(program,0)+1
answer={'manifest':[{'gl_id':g,'title':t,'pdf_path':p} for g,t,p,_ in rows],'license_count':len(rows),'download_count':len({p for _,_,p,_ in rows}),'program_counts':dict(sorted(programs.items()))}
fingerprints={'license_count':{'correct':len(rows),'naive':naive,'tol':0},'download_count':{'correct':answer['download_count'],'naive':naive,'tol':0}}

c.close()
print(json.dumps({'task_id':'ofac_sanctions.g11w_27','answer':answer,'fingerprints':fingerprints},sort_keys=True))
