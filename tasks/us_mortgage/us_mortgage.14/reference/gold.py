import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import os
import duckdb
os.chdir(f"{_DATA_ROOT}/us_mortgage")
con = duckdb.connect("output/duckdb/us_mortgage.duckdb", read_only=True)
con.execute("SET threads=1")

query = """SELECT SUM(TRY_CAST(income AS DOUBLE)) FILTER (WHERE TRY_CAST(income AS DOUBLE)>0), AVG(TRY_CAST(debt_to_income_ratio AS DOUBLE)) FROM fact_hmda_applications WHERE activity_year='2024'"""
raw_income, dti=con.execute(query).fetchone()
income_values=[r[0] for r in con.execute("SELECT TRY_CAST(income AS DOUBLE) FROM fact_hmda_applications WHERE activity_year='2024' AND TRY_CAST(income AS DOUBLE)>0").fetchall()]
dti_values=[r[0] for r in con.execute("SELECT TRY_CAST(debt_to_income_ratio AS DOUBLE) FROM fact_hmda_applications WHERE activity_year='2024' AND TRY_CAST(debt_to_income_ratio AS DOUBLE) IS NOT NULL").fetchall()]
assert sum(income_values)==raw_income
assert abs(sum(dti_values)/len(dti_values)-dti)<1e-9
income_scale=1000
ratio_scale=100
income_usd=raw_income*income_scale
fraction=dti/ratio_scale
answer={'income_unit':'thousands of currency units' if income_usd/raw_income==income_scale else 'base currency','dti_unit':'rate-point convention' if round(dti/fraction)==ratio_scale else 'ratio convention','income_sum_usd':income_usd,'dti_mean_percent':round(dti,6)}
naive={'income_unit':'base currency','dti_unit':'ratio convention','income_sum_usd':raw_income,'dti_mean_percent':round(fraction,6)}
cross_check='agree:SQL aggregates and independent Python raw-value aggregation'

fingerprints = {k: {"correct": v, "naive": naive.get(k), "tol": 0.000001 if isinstance(v, float) else 0, "context": k.replace("_", " ")} for k, v in answer.items()}
print(json.dumps({"task_id": "us_mortgage.14", "answer": answer, "cross_check": cross_check, "fingerprints": fingerprints}, sort_keys=True))
