import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb,json
DB=f"{_DATA_ROOT}/us_automotive_quality_supply_chain/output/duckdb/us_automotive_quality_supply_chain.duckdb"
c=duckdb.connect(DB,read_only=True); make='CUMMINS'
r=c.execute("select count(*),count(distinct nhtsa_campaign_number),sum(try_cast(potential_units_affected as bigint)),count(*)-count(distinct nhtsa_campaign_number) from fact_recall_campaign where upper(make)=?",[make.upper()]).fetchone(); a={"campaign_count":int(r[1]),"affected_units":int(r[2] or 0),"source_rows":int(r[0]),"row_reconciliation_delta":int(r[3])}; print(json.dumps({"task_id":'us_automotive_quality_supply_chain.g11r_01',"answer":a,"fingerprints":{"campaign_units":{"correct":a["affected_units"],"naive":a["affected_units"]*2,"tol":0}}},separators=(",",":")))
