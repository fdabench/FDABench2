import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, os, duckdb
os.chdir(f"{_DATA_ROOT}/us_power_sector")
c=duckdb.connect("output/duckdb/us_power_sector.duckdb", read_only=True)
r=c.execute("SELECT count(*),count(*) FILTER(WHERE operating_time_hours IS NULL),sum(operating_time_hours) FROM fact_cems_hourly_emissions WHERE year BETWEEN 2018 AND 2025").fetchone()
bridge=c.execute("""SELECT sum(u.unit_hours*m.map_count) FROM (SELECT plant_id_epa,emissions_unit_id_epa,sum(operating_time_hours) unit_hours FROM fact_cems_hourly_emissions WHERE year BETWEEN 2018 AND 2025 GROUP BY 1,2) u JOIN (SELECT plant_id_epa,emissions_unit_id_epa,count(*) map_count FROM bridge_eia_camd_subplant GROUP BY 1,2) m USING(plant_id_epa,emissions_unit_id_epa)""").fetchone()[0]
answer={"duration_reconciliation_hours":round(float(r[2])-r[0],2),"weighted_operating_hours":round(float(r[2]),2),"monitoring_rows":int(r[0]),"missing_duration_rows":int(r[1])}
fingerprints={"duration_reconciliation_hours":{"correct":answer["duration_reconciliation_hours"],"naive":0.0,"tol":0.01,"context":"hours"},"weighted_operating_hours":{"correct":answer["weighted_operating_hours"],"naive":float(r[0]),"tol":0.01,"context":"hours"},"monitoring_rows":{"correct":answer["monitoring_rows"],"naive":int(r[0]-r[1]),"tol":0,"context":"rows"},"missing_duration_rows":{"correct":answer["missing_duration_rows"],"naive":0,"tol":0,"context":"rows"},"bridge_fanout_hours":{"correct":answer["weighted_operating_hours"],"naive":round(float(bridge),2),"tol":0.01,"context":"hours"}}
print(json.dumps({"task_id":"us_power_sector.18","answer":answer,"cross_check":"full-feed duration and row-count reconciliation","fingerprints":fingerprints},sort_keys=True,separators=(",",":")))
