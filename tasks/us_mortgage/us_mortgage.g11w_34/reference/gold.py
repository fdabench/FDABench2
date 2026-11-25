import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb

DB = f"{_DATA_ROOT}/us_mortgage/output/duckdb/us_mortgage.duckdb"
c = duckdb.connect(DB, read_only=True)
c.execute("SET threads = 1")
TASK_ID = 'us_mortgage.g11w_34'

c.execute("""CREATE TEMP VIEW rates AS SELECT action_taken, try_cast(interest_rate AS DOUBLE) AS rate,
 try_cast(loan_amount AS DOUBLE) AS amount FROM fact_hmda_applications""")
c.execute("CREATE TEMP VIEW priced_actions AS SELECT action_taken FROM rates GROUP BY 1 HAVING count(rate)>0")
n,amount,weighted = c.execute("""SELECT count(*),sum(amount),sum(rate*amount)/sum(amount)
 FROM rates JOIN priced_actions USING(action_taken) WHERE rate IS NOT NULL""").fetchone()
total,wrong_weighted = c.execute('SELECT count(*),sum(coalesce(rate,0)*amount)/sum(amount) FROM rates').fetchone()
answer = dict(priced_applications=n,priced_loan_dollars=int(amount),weighted_rate_pct=round(weighted,4),rate_coverage_pct=round(100*n/total,2))
naive = dict(weighted_rate_pct=round(wrong_weighted,4),priced_applications=total)
tolerances = dict(weighted_rate_pct=0.0001,rate_coverage_pct=0.01)

fingerprints = {key: {"correct": value, "naive": naive.get(key), "tol": tolerances.get(key, 0), "context": key} for key, value in answer.items()}
print(json.dumps({"task_id": TASK_ID, "answer": answer, "fingerprints": fingerprints}, sort_keys=True, separators=(",", ":")))
