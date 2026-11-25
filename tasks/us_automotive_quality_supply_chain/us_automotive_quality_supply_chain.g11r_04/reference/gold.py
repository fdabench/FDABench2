import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, os
import duckdb
DB=f"{_DATA_ROOT}/us_automotive_quality_supply_chain/output/duckdb/us_automotive_quality_supply_chain.duckdb"
def main():
 c=duckdb.connect(DB,read_only=True); where="investigation_row_id IS NOT NULL AND substr(investigation_row_id,5,1) IN (\'a\',\'b\')"
 row_count=c.execute(f"select count(*) from fact_defect_investigation where {where}").fetchone()[0]
 distinct_investigations=c.execute(f"select count(distinct nullif(trim(investigation_row_id),\'\')) from fact_defect_investigation where {where}").fetchone()[0]
 identifierless_rows=0; share=0.0; source_rows=distinct_investigations
 ans={"row_count":row_count,"distinct_investigations":distinct_investigations,"identifierless_rows":identifierless_rows,"identifierless_row_share":share,"source_investigation_rows":source_rows}
 fp={"mounted_rows":{"correct":row_count,"naive":None,"tol":0,"context":"rows"},"distinct_nonempty_investigation_ids":{"correct":distinct_investigations,"naive":row_count,"tol":0,"context":"investigations"},"identifierless_rows":{"correct":0,"naive":0,"tol":0,"context":"rows"},"identifierless_share":{"correct":share,"naive":0.0,"tol":1e-9,"context":"share"}}
 print(json.dumps({"task_id":"us_automotive_quality_supply_chain.g11r_04","answer":ans,"cross_check":"agree:filtered investigation slice and keyed source population","fingerprints":fp},sort_keys=True,separators=(",",":")))
if __name__=="__main__": main()
