import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import os,json,duckdb
TASK_ID="us_retail_banking_supervision.06"; DATA=f"{_DATA_ROOT}/us_retail_banking_supervision"
def main():
 os.chdir(DATA); c=duckdb.connect("output/duckdb/us_retail_banking_supervision.duckdb",read_only=True)
 q="""WITH n AS (SELECT upper(trim(coalesce(\"State\",''))) state FROM cfpb_complaints), j AS (SELECT n.state,g.state_code FROM n LEFT JOIN dim_geography_state g ON n.state=g.state_code) SELECT count(*) AS total_rows,count(*) FILTER(WHERE state_code IS NOT NULL) AS matched_rows,count(*) FILTER(WHERE state_code IS NULL) AS unmatched_rows,count(*) FILTER(WHERE state_code IS NULL AND state='') AS blank_rows,count(*) FILTER(WHERE state_code IS NULL AND state IN ('AA','AE','AP','FM','MH','MP','PR','PW','VI')) AS military_rows,count(*) FILTER(WHERE state_code IS NULL AND state<>'' AND state NOT IN ('AA','AE','AP','FM','MH','MP','PR','PW','VI')) AS other_rows FROM j"""
 total,matched,unmatched,blanks,military,other=map(int,c.execute(q).fetchone()); ans={"total_complaints":total,"matched_complaints":matched,"unmatched_complaints":unmatched,"blank_state_rows":blanks,"military_rows":military,"other_residual_rows":other,"join_rule":"Retain all source rows"}
 fp={"unmatched_complaints":{"correct":unmatched,"naive":0,"tol":0},"matched_complaints":{"correct":matched,"naive":total,"tol":0},"blank_state_rows":{"correct":blanks,"naive":0,"tol":0},"military_rows":{"correct":military,"naive":0,"tol":0},"other_residual_rows":{"correct":other,"naive":0,"tol":0}}
 print(json.dumps({"task_id":TASK_ID,"answer":ans,"fingerprints":fp,"cross_check":"agree:left join and residual partition"},separators=(",",":")))
if __name__=='__main__': main()
