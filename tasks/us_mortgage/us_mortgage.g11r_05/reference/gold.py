import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb,json,os
SCENARIO_DIR=f"{_DATA_ROOT}/us_mortgage"; DB_PATH=os.path.join(SCENARIO_DIR,"output/duckdb/us_mortgage.duckdb")
def main():
 c=duckdb.connect(DB_PATH,read_only=True)
 q="""SELECT COUNT(*) total, COUNT(*) FILTER(WHERE acs_year IS NOT NULL) tract, COUNT(*) FILTER(WHERE enterprise IS NOT NULL AND activity_year IS NOT NULL) ent, COUNT(*) FILTER(WHERE acs_year IS NULL AND enterprise IS NULL AND activity_year IS NULL) unmarked FROM origination_hmda WHERE activity_year='2021'"""
 total,tract,ent,unm=map(int,c.execute(q).fetchone()); ans={"tract_context_rows":tract,"enterprise_context_rows":ent,"unmarked_rows":unm,"staging_rows":total}; fps={k:{"correct":v,"naive":total if k=="enterprise_context_rows" else (0 if k=="unmarked_rows" else total-ent),"tol":0,"context":"rows"} for k,v in ans.items()}; print(json.dumps({"task_id":"us_mortgage.g11r_05","answer":ans,"cross_check":"agree:marker partition","fingerprints":fps},separators=(",",":")))
if __name__=="__main__": main()
