import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb,json
c=duckdb.connect(f"{_DATA_ROOT}/us_mortgage/output/duckdb/us_mortgage.duckdb",read_only=True)
r=c.execute("with x as(select try_cast(loan_to_value_ratio as double)v from fact_hmda_applications where activity_year='2020') select count(*) filter(where v between 0 and 100),round(avg(v) filter(where v between 0 and 100),4),count(*) filter(where v between 0 and 100 and v>80) from x").fetchone(); ans=dict(zip(['usable_rows','mean_ltv_pct','above_80_rows'],r))
print(json.dumps({"task_id":"us_mortgage.g11k_mtg-r1-09_t2","answer":ans,"fingerprints":{}},sort_keys=True,separators=(",",":")))
