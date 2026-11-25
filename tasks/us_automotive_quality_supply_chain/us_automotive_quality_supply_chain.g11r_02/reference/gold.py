import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb,json
DB=f"{_DATA_ROOT}/us_automotive_quality_supply_chain/output/duckdb/us_automotive_quality_supply_chain.duckdb"
c=duckdb.connect(DB,read_only=True); make='Toyota'
r=c.execute("select count(*),count(distinct nhtsa_campaign_number),sum(try_cast(potential_units_affected as bigint)),count(*)-count(distinct nhtsa_campaign_number) from fact_recall_campaign where upper(make)=?",[make.upper()]).fetchone()
u=c.execute("select coalesce(sum(campaign_units),0) from (select nhtsa_campaign_number,max(try_cast(potential_units_affected as bigint)) campaign_units from fact_recall_campaign where upper(make)=? group by nhtsa_campaign_number)",[make.upper()]).fetchone()[0]
a={"campaign_count":int(r[1]),"affected_units":int(u),"source_rows":int(r[0]),"row_reconciliation_delta":int(r[3])}; print(json.dumps({"task_id":'us_automotive_quality_supply_chain.g11r_02',"answer":a,"fingerprints":{"campaign_units":{"correct":a["affected_units"],"naive":int(r[2] or 0),"tol":0}}},separators=(",",":")))

