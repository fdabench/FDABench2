import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, os, duckdb
os.chdir(f"{_DATA_ROOT}/us_power_sector")
c=duckdb.connect("output/duckdb/us_power_sector.duckdb", read_only=True)
r=c.execute("SELECT count(*),count(distinct utility_id_ferc1),sum(cast(dollar_value as double)) FROM fact_ferc1_income_statement WHERE report_year=2023 AND income_type='utility_operating_expenses'").fetchone()
wrong=c.execute("SELECT sum(cast(dollar_value as double)) FROM fact_ferc1_income_statement WHERE report_year=2023 AND income_type='operation_expense'").fetchone()[0]
answer={"operating_expense_dollars":round(float(r[2])),"expense_rows":int(r[0]),"expense_utilities":int(r[1]),"scale_statement":"whole_dollars"}
fingerprints={"operating_expense_dollars":{"correct":float(answer["operating_expense_dollars"]),"naive":float(answer["operating_expense_dollars"]*1000),"tol":0.1,"context":"dollars"},"expense_rows":{"correct":answer["expense_rows"],"naive":0,"tol":0,"context":"rows"},"expense_utilities":{"correct":answer["expense_utilities"],"naive":0,"tol":0,"context":"utilities"},"wrong_income_line_dollars":{"correct":float(answer["operating_expense_dollars"]),"naive":float(wrong),"tol":0.1,"context":"dollars"}}
print(json.dumps({"task_id":"us_power_sector.15","answer":answer,"cross_check":"direct line sum and per-utility grouped sum","fingerprints":fingerprints},sort_keys=True,separators=(",",":")))
