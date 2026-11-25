import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb
os.chdir(f"{_DATA_ROOT}/us_mortgage")
con = duckdb.connect("output/duckdb/us_mortgage.duckdb", read_only=True)
con.execute("SET threads=1")

window = "date BETWEEN '2020-01-01' AND '2024-12-31'"
total, dates = con.execute('SELECT count(*), count(DISTINCT date) FROM macro WHERE '+window).fetchone()
groups = con.execute('SELECT date, count(*) FROM macro WHERE '+window+' GROUP BY date').fetchall()
assert total == sum(n for d,n in groups) and dates == len(groups)
excess=total-dates
assert excess == sum(n-1 for d,n in groups)
answer={'total_rows':total,'distinct_dates':dates,'excess_rows':excess,'date_key_verdict':'unique' if excess==0 else 'not unique'}
naive={'total_rows':dates,'excess_rows':0,'date_key_verdict':'unique'}
cross_check='agree:aggregate counts and per-date groups'

fingerprints = {k: {"correct": v, "naive": naive.get(k), "tol": 0.000001 if isinstance(v, float) else 0, "context": k.replace("_", " ")} for k, v in answer.items()}
print(json.dumps({"task_id": "us_mortgage.10", "answer": answer, "cross_check": cross_check, "fingerprints": fingerprints}, sort_keys=True))
