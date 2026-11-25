import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb
DB=f'{_DATA_ROOT}/ofac_sanctions/output/duckdb/ofac_sanctions.duckdb'
c=duckdb.connect(DB,read_only=True)

rows=c.execute("select quarter(settlement_date),sum(penalty_amount_usd) from fact_enforcement_settlement where year=2023 group by 1 order by 1").fetchall()
naive=c.execute("select quarter(s.settlement_date),sum(s.penalty_amount_usd) from fact_enforcement_settlement s where year=2023 and exists(select 1 from fact_enforcement_violation v where v.case_id=s.case_id) group by 1 order by 1").fetchall()
amounts=[round(v,2) for _,v in rows]
total=round(sum(amounts),2)
best=max(rows,key=lambda r:(r[1],-r[0]))
answer={'quarterly_penalties':amounts,'annual_penalties':total,'largest_quarter':best[0],'largest_quarter_share':round(best[1]*100/total,4)}
fingerprints={'annual_penalties':{'correct':total,'naive':round(sum(v for _,v in naive),2),'tol':0.01},'quarterly_penalties':{'correct':amounts,'naive':[round(v,2) for _,v in naive],'tol':0}}

c.close()
print(json.dumps({'task_id':'ofac_sanctions.g11w_25','answer':answer,'fingerprints':fingerprints},sort_keys=True))
