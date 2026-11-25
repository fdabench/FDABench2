import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb

DB = f"{_DATA_ROOT}/us_mortgage/output/duckdb/us_mortgage.duckdb"
c = duckdb.connect(DB, read_only=True)
c.execute("SET threads = 1")
TASK_ID = 'us_mortgage.g11w_33'

query = """SELECT count(*), count(*) FILTER (WHERE try_cast(median_household_income AS DOUBLE) < 75000),
 median(try_cast(median_household_income AS DOUBLE)), avg(try_cast(median_home_value AS DOUBLE))
 FROM origination_hmda {predicate}"""
n,low,income,home = c.execute(query.format(predicate='WHERE acs_year IS NOT NULL')).fetchone()
wrong_n,wrong_low,_,_ = c.execute(query.format(predicate='')).fetchone()
answer = dict(tract_observations=n,lower_income_share_pct=round(100*low/n,2),median_household_income=round(income,2),mean_home_value=round(home,2))
naive = dict(tract_observations=wrong_n,lower_income_share_pct=round(100*wrong_low/wrong_n,2))
tolerances = dict(lower_income_share_pct=0.01,median_household_income=0.01,mean_home_value=0.01)

fingerprints = {key: {"correct": value, "naive": naive.get(key), "tol": tolerances.get(key, 0), "context": key} for key, value in answer.items()}
print(json.dumps({"task_id": TASK_ID, "answer": answer, "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))
