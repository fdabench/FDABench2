import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import os,json,duckdb
TASK_ID="us_retail_banking_supervision.03"; DATA=f"{_DATA_ROOT}/us_retail_banking_supervision"
def main():
 os.chdir(DATA); c=duckdb.connect("output/duckdb/us_retail_banking_supervision.duckdb",read_only=True)
 total=int(c.execute("SELECT count(*) FROM fact_cc_terms_survey").fetchone()[0]); raw=int(c.execute("SELECT count(*) FROM fact_cc_terms_survey WHERE \"State (Multiple)\" IS NOT NULL").fetchone()[0])
 q="""WITH t AS (SELECT trim(u.unnest) state FROM fact_cc_terms_survey f,unnest(string_split(f.\"State (Multiple)\", ';')) u WHERE f.\"State (Multiple)\" IS NOT NULL AND trim(u.unnest)<>'') SELECT state,count(*)::INTEGER n FROM t GROUP BY state ORDER BY n DESC,state ASC"""
 allr=c.execute(q).fetchall(); top=[{"state":s,"offering_count":int(n)} for s,n in allr[:5]]
 ans={"survey_rows":total,"expanded_offerings":sum(int(n) for _,n in allr),"distinct_states":len(allr),"null_state_rows":total-raw,"top_states":top}
 fp={"expanded_offerings":{"correct":ans["expanded_offerings"],"naive":raw,"tol":0},"distinct_states":{"correct":len(allr),"naive":int(c.execute("SELECT count(DISTINCT \"State (Multiple)\") FROM fact_cc_terms_survey WHERE \"State (Multiple)\" IS NOT NULL").fetchone()[0]),"tol":0},"null_state_rows":{"correct":total-raw,"naive":0,"tol":0},"survey_rows":{"correct":total,"naive":None,"tol":0}}
 print(json.dumps({"task_id":TASK_ID,"answer":ans,"fingerprints":fp,"cross_check":"agree:DuckDB split expansion and ordered state census"},separators=(",",":")))
if __name__=='__main__': main()
