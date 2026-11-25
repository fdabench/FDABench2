import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, os, duckdb
os.chdir(f"{_DATA_ROOT}/us_power_sector")
c=duckdb.connect("output/duckdb/us_power_sector.duckdb", read_only=True)
a=c.execute("""SELECT count(*),sum(try_cast("Nameplate Capacity (MW)" AS DOUBLE)) FROM dim_generator_yearly_operable WHERE report_year=2023""").fetchone()
r=c.execute("""SELECT count(*),sum(try_cast("Nameplate Capacity (MW)" AS DOUBLE)) FROM dim_generator_yearly_retired_and_canceled WHERE report_year=2023 AND Status='RE'""").fetchone()
answer={"in_service_nameplate_mw":round(float(a[1]),1),"outside_service_nameplate_mw":round(float(r[1]),1),"in_service_generator_rows":int(a[0]),"outside_service_generator_rows":int(r[0])}
fingerprints={"in_service_nameplate_mw":{"correct":answer["in_service_nameplate_mw"],"naive":round(float(a[1]+r[1]),1),"tol":0.1,"context":"MW"},"outside_service_nameplate_mw":{"correct":answer["outside_service_nameplate_mw"],"naive":0.0,"tol":0.1,"context":"MW"},"in_service_generator_rows":{"correct":answer["in_service_generator_rows"],"naive":int(a[0]+r[0]),"tol":0,"context":"generators"},"outside_service_generator_rows":{"correct":answer["outside_service_generator_rows"],"naive":0,"tol":0,"context":"generators"}}
print(json.dumps({"task_id":"us_power_sector.13","answer":answer,"cross_check":"operable plus RE decomposition","fingerprints":fingerprints},sort_keys=True,separators=(",",":")))
