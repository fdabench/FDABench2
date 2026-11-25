import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json,duckdb,os
TASK_ID="ny_labor_market.g11r_04"
os.chdir(f"{_DATA_ROOT}/ny_labor_market")
c=duckdb.connect("output/duckdb/ny_labor_market.duckdb",read_only=True); c.execute("set disabled_optimizers='statistics_propagation'")
r=c.execute("SELECT TRY_CAST(MNTH1EMP AS BIGINT),TRY_CAST(MNTH2EMP AS BIGINT),TRY_CAST(MNTH3EMP AS BIGINT) FROM fact_nys_qcew_quarterly WHERE AREATYPE='State' AND AREA='New York State' AND NAICS='00' AND Owner='Total Private and Government' AND YEAR=2021 AND QUARTER='1'").fetchone(); assert r; m1,m2,m3=r; naive=round((m1+m2+m3)/3); assert m1!=naive
a={"quarterly_employment":m1,"timing_reference":"Opening-month observation","first_month_employment":m1,"second_month_employment":m2,"third_month_employment":m3}; f={k:{"correct":v,"naive":None,"tol":0,"context":"workers"} for k,v in a.items() if k!="timing_reference"}; f["timing_selected_workers"]={"correct":m1,"naive":(m1+m2+m3)/3,"tol":0,"context":"workers"}; print(json.dumps({"task_id":TASK_ID,"answer":a,"fingerprints":f,"cross_check":"NYS quarterly row verified directly"},sort_keys=True,separators=(",",":")))
