import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb

DB = f"{_DATA_ROOT}/us_mortgage/output/duckdb/us_mortgage.duckdb"
c = duckdb.connect(DB, read_only=True)
c.execute("SET threads = 1")
TASK_ID = 'us_mortgage.g11w_35'

c.execute("CREATE TEMP VIEW leverage AS SELECT try_cast(loan_to_value_ratio AS DOUBLE) AS ltv FROM fact_hmda_applications")
n,mean,high = c.execute('SELECT count(*),avg(ltv),count(*) FILTER(WHERE ltv>80) FROM leverage WHERE ltv BETWEEN 0 AND 100').fetchone()
excluded = c.execute('SELECT count(*) FROM leverage WHERE ltv NOT BETWEEN 0 AND 100').fetchone()[0]
wrong_n,wrong_mean,wrong_high = c.execute('SELECT count(ltv),avg(ltv),count(*) FILTER(WHERE ltv>80) FROM leverage').fetchone()
answer = dict(usable_ltv_applications=n,excluded_numeric_ltv=excluded,mean_ltv_pct=round(mean,4),above_80_share_pct=round(100*high/n,2))
naive = dict(usable_ltv_applications=wrong_n,mean_ltv_pct=round(wrong_mean,4),above_80_share_pct=round(100*wrong_high/wrong_n,2))
tolerances = dict(mean_ltv_pct=0.0001,above_80_share_pct=0.01)

fingerprints = {key: {"correct": value, "naive": naive.get(key), "tol": tolerances.get(key, 0), "context": key} for key, value in answer.items()}
print(json.dumps({"task_id": TASK_ID, "answer": answer, "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))
