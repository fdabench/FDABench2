import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import duckdb,json
DB=f"{_DATA_ROOT}/us_automotive_quality_supply_chain/output/duckdb/us_automotive_quality_supply_chain.duckdb"
c=duckdb.connect(DB,read_only=True); make='FORD'
r=c.execute("select count(*),count(distinct nhtsa_campaign_number),count(*) filter(where nullif(trim(nhtsa_campaign_number),'') is null) from fact_defect_investigation where upper(make)=?",[make.upper()]).fetchone(); a={"row_count":int(r[0]),"distinct_investigations":int(r[1]),"identifierless_rows":int(r[2]),"identifierless_row_share":round(r[2]/r[0],4) if r[0] else 0.0,"source_investigation_rows":int(r[0])}; print(json.dumps({"task_id":'us_automotive_quality_supply_chain.g11r_03',"answer":a,"fingerprints":{"row_count":{"correct":a["row_count"],"naive":a["distinct_investigations"],"tol":0}}},separators=(",",":")))
