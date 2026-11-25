import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb
os.chdir(f"{_DATA_ROOT}/us_mortgage")
con = duckdb.connect("output/duckdb/us_mortgage.duckdb", read_only=True)
con.execute("SET threads=1")

base = """FROM fact_hmda_applications a JOIN dim_loan_features f ON a.loan_feature_id=f.loan_feature_id WHERE a.activity_year='2024' AND f.loan_purpose IN ('31','32')"""
query = "SELECT count(*) FILTER (WHERE a.action_taken='1'), count(*) FILTER (WHERE a.action_taken='2') "
values=con.execute(query+base).fetchone()
assert values == con.execute(query+base.replace('fact_hmda_applications','fact_applications')).fetchone()
regular=con.execute("SELECT count(*) "+base+" AND a.action_taken='1' AND f.loan_purpose='31'").fetchone()[0]
answer=dict(zip(['refinance_originated_rows','approved_not_accepted_rows'],values))
naive={'refinance_originated_rows':regular,'approved_not_accepted_rows':0}
cash_out=con.execute("SELECT count(*) "+base+" AND a.action_taken='1' AND f.loan_purpose='32'").fetchone()[0]
assert regular + cash_out == values[0]
answer.update(regular_refinance_originated_rows=regular, cash_out_refinance_originated_rows=cash_out)
naive.update(regular_refinance_originated_rows=values[0], cash_out_refinance_originated_rows=values[0])
cross_check='agree:fact and independent application replica'

fingerprints = {k: {"correct": v, "naive": naive.get(k), "tol": 0.000001 if isinstance(v, float) else 0, "context": k.replace("_", " ")} for k, v in answer.items()}
print(json.dumps({"task_id": "us_mortgage.13", "answer": answer, "cross_check": cross_check, "fingerprints": fingerprints}, sort_keys=True))
