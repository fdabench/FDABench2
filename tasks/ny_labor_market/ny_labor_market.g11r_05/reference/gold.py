import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json,duckdb,os
TASK_ID="ny_labor_market.g11r_05"
os.chdir(f"{_DATA_ROOT}/ny_labor_market")
c=duckdb.connect("output/duckdb/ny_labor_market.duckdb",read_only=True); c.execute("set disabled_optimizers='statistics_propagation'")
r=c.execute("select disclosure_code,try_cast(qtrly_estabs as double) from fact_qcew_quarterly_ny where year=2024 and qtr='2'").fetchall(); w=[v for code,v in r if code=='-']; o=[v for code,v in r if code!='-']; b=[v for code,v in r if code is None]; n=[v for code,v in r if code not in (None,'-')]; a={"suppressed_rows":len(w),"published_rows":len(o),"blank_disclosure_rows":len(b),"published_mean_establishments":round(sum(o)/len(o),4),"zero_filled_mean_establishments":round(sum(o)/len(r),4),"nonblank_only_mean_establishments":round(sum(n)/len(n),4)}; naive=[len(r),len(n),len(w),a['zero_filled_mean_establishments'],a['published_mean_establishments'],a['published_mean_establishments']]; f={k:{"correct":v,"naive":nv,"tol":0.0001 if 'mean' in k else 0,"context":"establishments per source row" if 'mean' in k else "rows"} for (k,v),nv in zip(a.items(),naive)}; assert all(v['correct']!=v['naive'] for v in f.values()); print(json.dumps({"task_id":TASK_ID,"answer":a,"fingerprints":f,"cross_check":"Python disclosure partitions verified for requested quarter"},sort_keys=True,separators=(",",":")))
