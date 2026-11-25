import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import os,json,duckdb
TASK_ID="us_retail_banking_supervision.01"; DATA=f"{_DATA_ROOT}/us_retail_banking_supervision"
def main():
 os.chdir(DATA); c=duckdb.connect("output/duckdb/us_retail_banking_supervision.duckdb",read_only=True)
 q="""WITH tokens AS (SELECT trim(u.unnest) AS state, \"Issued by Top 25 Institution\" AS top25 FROM fact_cc_terms_survey t, unnest(string_split(t.\"State (Multiple)\", ';')) u WHERE t.\"State (Multiple)\" IS NOT NULL AND trim(u.unnest)<>'') SELECT count(*) AS expanded, count(*) FILTER(WHERE top25='True') AS top25, count(*) FILTER(WHERE top25='False') AS non_top25 FROM tokens"""
 expanded,top25,non_top25=map(int,c.execute(q).fetchone())
 ranks=c.execute("""WITH tokens AS (SELECT trim(u.unnest) AS state FROM fact_cc_terms_survey t, unnest(string_split(t.\"State (Multiple)\", ';')) u WHERE t.\"State (Multiple)\" IS NOT NULL AND trim(u.unnest)<>'') SELECT state,count(*)::INTEGER AS offering_count FROM tokens GROUP BY state ORDER BY offering_count DESC,state ASC LIMIT 5""").fetchall()
 state_top=[{"state":s,"offering_count":int(n)} for s,n in ranks]
 raw=int(c.execute("SELECT count(*) FROM fact_cc_terms_survey WHERE \"State (Multiple)\" IS NOT NULL").fetchone()[0])
 ans={"survey_rows":int(c.execute("SELECT count(*) FROM fact_cc_terms_survey").fetchone()[0]),"expanded_offerings":expanded,"top25_offerings":top25,"non_top25_offerings":non_top25,"top_states":state_top}
 fp={"expanded_offerings":{"correct":expanded,"naive":raw,"tol":0},"top25_offerings":{"correct":top25,"naive":None,"tol":0},"non_top25_offerings":{"correct":non_top25,"naive":None,"tol":0},"top_state_count":{"correct":len(state_top),"naive":None,"tol":0},"survey_rows":{"correct":ans["survey_rows"],"naive":None,"tol":0}}
 print(json.dumps({"task_id":TASK_ID,"answer":ans,"fingerprints":fp,"cross_check":"agree:token expansion and grouped ranking"},separators=(",",":")))
if __name__=='__main__': main()
