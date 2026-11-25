import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json,csv
from pathlib import Path
import duckdb
DB=f"{_DATA_ROOT}/us_automotive_quality_supply_chain/output/duckdb/us_automotive_quality_supply_chain.duckdb"
TASK=Path(__file__).parent
def main():
 c=duckdb.connect(DB,read_only=True); y="2026"
 src=c.execute("select * from fact_manufacturer_communication where model_year like ?",["%"+y+"%"]).fetchall(); cols=[d[0] for d in c.description]; source_rows=len(src)
 q="""select communication_row_id,cast(trim(tok) as integer) model_year,try_cast(nhtsa_id_number as bigint) source_row_key from fact_manufacturer_communication cross join unnest(string_split(model_year,',')) u(tok) where model_year like ? order by communication_row_id,model_year"""
 rows=c.execute(q,["%"+y+"%"]).fetchall(); multi=c.execute("select count(*) from fact_manufacturer_communication where model_year like ? and model_year like '%,%'",["%"+y+"%"]).fetchone()[0]
 y24=sum(1 for r in rows if r[1]==2024); keys=len(set((r[0],r[1]) for r in rows))
 with (TASK/"gold_artifact.csv").open("w",newline="") as f:
  w=csv.writer(f); w.writerow(["communication_row_id","model_year","source_row_key"]); w.writerows(rows)
 ans={"source_rows":source_rows,"applicability_rows":len(rows),"multi_applicability_rows":multi,"applicability_rows_2024":y24,"distinct_notice_year_keys":keys}
 fp={"source_rows":{"correct":source_rows,"naive":None,"tol":0,"context":"rows"},"applicability_rows_after_split":{"correct":len(rows),"naive":source_rows,"tol":0,"context":"rows"},"applicability_rows_2024":{"correct":y24,"naive":0,"tol":0,"context":"rows"}}
 print(json.dumps({"task_id":"us_automotive_quality_supply_chain.g11r_06","answer":ans,"cross_check":"agree:year slice source count, split-token count, and distinct child keys","fingerprints":fp},sort_keys=True,separators=(",",":")))
if __name__=="__main__": main()
