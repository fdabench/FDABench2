import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb
os.chdir(f"{_DATA_ROOT}/us_mortgage")
con = duckdb.connect("output/duckdb/us_mortgage.duckdb", read_only=True)
con.execute("SET threads=1")

con.execute("CREATE TEMP VIEW scoped AS SELECT * FROM origination_hmda WHERE coalesce(acs_year, activity_year, year) = '2023'")
values = con.execute("""SELECT
 count(*) FILTER (WHERE acs_year IS NOT NULL),
 count(*) FILTER (WHERE enterprise IS NOT NULL AND activity_year IS NOT NULL),
 count(*) FILTER (WHERE acs_year IS NULL AND enterprise IS NULL AND activity_year IS NULL)
 FROM scoped""").fetchone()
total = con.execute("SELECT count(*) FROM scoped").fetchone()[0]
assert sum(values) == total
rows = con.execute("SELECT acs_year, enterprise, activity_year FROM scoped").fetchall()
assert values == (sum(a is not None for a,e,y in rows), sum(e is not None and y is not None for a,e,y in rows), sum(a is None and e is None and y is None for a,e,y in rows))
keys = ['tract_context_rows','enterprise_context_rows','unmarked_rows']
answer = dict(zip(keys,values)); naive = dict(zip(keys,[0,total,0]))
answer['staging_rows'] = total
naive['staging_rows'] = con.execute("SELECT count(*) FROM origination_hmda WHERE activity_year = '2023'").fetchone()[0]
cross_check = "agree:SQL marker partition and Python row classification"

fingerprints = {k: {"correct": v, "naive": naive.get(k), "tol": 0.000001 if isinstance(v, float) else 0, "context": k.replace("_", " ")} for k, v in answer.items()}
print(json.dumps({"task_id": "us_mortgage.06", "answer": answer, "cross_check": cross_check, "fingerprints": fingerprints}, sort_keys=True))
