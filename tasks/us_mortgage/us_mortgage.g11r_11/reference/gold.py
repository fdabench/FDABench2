import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb,json
c=duckdb.connect(f'{_DATA_ROOT}/us_mortgage/output/duckdb/us_mortgage.duckdb',read_only=True)
vals=[r[0] for r in c.execute('SELECT try_cast(loan_to_value_ratio AS DOUBLE) FROM fact_hmda_applications').fetchall()]
u=[x for x in vals if x is not None and 0<=x<=100]; ex=[x for x in vals if x is not None and not(0<=x<=100)]
ans={'usable_ltv_applications':len(u),'excluded_numeric_ltv':len(ex),'min_ltv_pct':round(min(u),4),'max_ltv_pct':round(max(u),4),'above_80_share_pct':round(100*sum(x>80 for x in u)/len(u),2)}
print(json.dumps({'task_id':'us_mortgage.g11r_11','answer':ans,'fingerprints':{}},sort_keys=True,separators=(',',':')))
