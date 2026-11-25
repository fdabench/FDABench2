import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb
os.chdir(f"{_DATA_ROOT}/us_mortgage")
con = duckdb.connect("output/duckdb/us_mortgage.duckdb", read_only=True)
con.execute("SET threads=1")

acs="read_csv_auto('output/datasets/origination/hmda/ext_acs_tract.csv',header=true)"
prior={r[0] for r in con.execute('SELECT DISTINCT census_tract FROM '+acs+' WHERE acs_year=2022').fetchall()}
current={r[0] for r in con.execute('SELECT DISTINCT census_tract FROM '+acs+' WHERE acs_year=2023').fetchall()}
removed=con.execute('SELECT count(*) FROM (SELECT DISTINCT census_tract FROM '+acs+' WHERE acs_year=2022 EXCEPT SELECT DISTINCT census_tract FROM '+acs+' WHERE acs_year=2023)').fetchone()[0]
assert removed==len(prior-current)
answer={'tracts_removed':removed,'prior_tracts':len(prior),'current_tracts':len(current),'shared_tracts':len(prior & current)}
raw_prior=con.execute('SELECT count(*) FROM '+acs+' WHERE acs_year=2022').fetchone()[0]
raw_current=con.execute('SELECT count(*) FROM '+acs+' WHERE acs_year=2023').fetchone()[0]
community_rows,community_keys=con.execute('SELECT count(*),count(DISTINCT census_tract_id) FROM geography_communities').fetchone()
naive={'tracts_removed':community_rows-community_keys,'prior_tracts':raw_prior,'current_tracts':raw_current,'shared_tracts':len(prior)}
cross_check='agree:SQL EXCEPT and independent Python set subtraction'

fingerprints = {k: {"correct": v, "naive": naive.get(k), "tol": 0.000001 if isinstance(v, float) else 0, "context": k.replace("_", " ")} for k, v in answer.items()}
print(json.dumps({"task_id": "us_mortgage.17", "answer": answer, "cross_check": cross_check, "fingerprints": fingerprints}, sort_keys=True))
