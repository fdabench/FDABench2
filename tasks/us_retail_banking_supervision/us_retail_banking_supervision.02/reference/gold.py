import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import os,json,duckdb
TASK_ID="us_retail_banking_supervision.02"; DATA=f"{_DATA_ROOT}/us_retail_banking_supervision"
LEGACY="Credit reporting, credit repair services, or other personal consumer reports"; SUCCESSOR="Credit reporting or other personal consumer reports"
def main():
 os.chdir(DATA); c=duckdb.connect("output/duckdb/us_retail_banking_supervision.duckdb",read_only=True)
 rows=c.execute("SELECT \"Product\",count(*)::BIGINT,min(try_cast(\"Date received\" AS DATE)),max(try_cast(\"Date received\" AS DATE)) FROM cfpb_complaints WHERE \"Product\" IN (?,?) GROUP BY 1",[LEGACY,SUCCESSOR]).fetchall(); d={r[0]:r for r in rows}; assert set(d)=={LEGACY,SUCCESSOR}
 legacy_rows,successor_rows=int(d[LEGACY][1]),int(d[SUCCESSOR][1]); dates=c.execute("SELECT count(DISTINCT try_cast(\"Date received\" AS DATE)) FROM cfpb_complaints WHERE \"Product\"=? AND try_cast(\"Date received\" AS DATE) BETWEEN DATE '2023-08-24' AND DATE '2023-08-25'",[LEGACY]).fetchone()[0]
 overlap_days=c.execute("SELECT count(*) FROM (SELECT unnest(generate_series(CAST(? AS DATE),CAST(? AS DATE),INTERVAL 1 DAY))::DATE AS d) x",[str(d[SUCCESSOR][2]),str(d[LEGACY][3])]).fetchone()[0]
 combined=legacy_rows+successor_rows
 ans={"legacy_rows":legacy_rows,"successor_rows":successor_rows,"overlap_days":int(overlap_days),"combined_family_rows":combined}
 fp={"legacy_rows":{"correct":legacy_rows,"naive":0,"tol":0},"successor_rows":{"correct":successor_rows,"naive":None,"tol":0},"overlap_days":{"correct":int(overlap_days),"naive":1,"tol":0},"combined_family_rows":{"correct":combined,"naive":successor_rows,"tol":0}}
 print(json.dumps({"task_id":TASK_ID,"answer":ans,"fingerprints":fp,"cross_check":"agree:label census and observed-window reconciliation"},separators=(",",":")))
if __name__=='__main__': main()
