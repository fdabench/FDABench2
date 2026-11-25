import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, os, duckdb
os.chdir(f"{_DATA_ROOT}/us_power_sector")
c=duckdb.connect("output/duckdb/us_power_sector.duckdb", read_only=True)
r=c.execute("""WITH x AS (SELECT "Plant Code", "Generator ID", max(try_cast(NULLIF(trim("Nameplate Capacity (MW)"),'') AS DOUBLE)) n, max(try_cast(NULLIF(trim("Summer Capacity (MW)"),'') AS DOUBLE)) s FROM dim_generator_yearly_operable WHERE report_year=2023 AND Status='OP' GROUP BY 1,2) SELECT sum(n),sum(s),sum(n)-sum(s),count(*) FILTER(WHERE s IS NULL),count(*) FROM x""").fetchone()
naive=c.execute("""SELECT count(*),sum(try_cast(NULLIF(trim("Nameplate Capacity (MW)"),'') AS DOUBLE)),sum(try_cast(NULLIF(trim("Summer Capacity (MW)"),'') AS DOUBLE)) FROM dim_generator_yearly_operable WHERE report_year=2023""").fetchone()
answer={"nameplate_mw":round(float(r[0]),1),"net_summer_mw":round(float(r[1]),1),"difference_mw":round(float(r[2]),1),"summer_missing_generators":int(r[3])}
fingerprints={"nameplate_mw":{"correct":answer["nameplate_mw"],"naive":round(float(naive[1]),1),"tol":0.05,"context":"MW"},"net_summer_mw":{"correct":answer["net_summer_mw"],"naive":round(float(naive[2]),1),"tol":0.05,"context":"MW"},"difference_mw":{"correct":answer["difference_mw"],"naive":0.0,"tol":0.05,"context":"MW"},"summer_missing_generators":{"correct":answer["summer_missing_generators"],"naive":0,"tol":0,"context":"generators"}}
print(json.dumps({"task_id":"us_power_sector.12","answer":answer,"cross_check":"generator-grain reduction and direct aggregation","fingerprints":fingerprints},sort_keys=True,separators=(",",":")))
