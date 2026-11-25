import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, os, duckdb
os.chdir(f"{_DATA_ROOT}/us_power_sector")
c=duckdb.connect("output/duckdb/us_power_sector.duckdb", read_only=True)
op_rows, excluded_rows, op_cap, excluded_cap = c.execute("""
 SELECT count(*) FILTER (WHERE Status='OP'), count(*) FILTER (WHERE Status<>'OP'),
        sum(try_cast("Nameplate Capacity (MW)" AS DOUBLE)) FILTER (WHERE Status='OP'),
        sum(try_cast("Nameplate Capacity (MW)" AS DOUBLE)) FILTER (WHERE Status<>'OP')
 FROM dim_generator_yearly_operable WHERE report_year=2023
""").fetchone()
by_status = c.execute("""SELECT Status,count(*) n,sum(try_cast("Nameplate Capacity (MW)" AS DOUBLE)) cap FROM dim_generator_yearly_operable WHERE report_year=2023 GROUP BY Status""").fetchall()
answer={"operating_nameplate_mw":round(float(op_cap),1),"operating_generator_rows":int(op_rows),"excluded_generator_rows":int(excluded_rows),"excluded_nameplate_mw":round(float(excluded_cap),1)}
fingerprints={"operating_nameplate_mw":{"correct":answer["operating_nameplate_mw"],"naive":round(float(c.execute("""SELECT sum(try_cast("Nameplate Capacity (MW)" AS DOUBLE)) FROM dim_generator_yearly_operable WHERE report_year=2023 AND Status<>''""").fetchone()[0]),1),"tol":0.05,"context":"MW"},"operating_generator_rows":{"correct":answer["operating_generator_rows"],"naive":int(c.execute("""SELECT count(*) FROM dim_generator_yearly_operable WHERE report_year=2023 AND Status<>''""").fetchone()[0]),"tol":0,"context":"generator rows"},"excluded_generator_rows":{"correct":answer["excluded_generator_rows"],"naive":0,"tol":0,"context":"generator rows"},"excluded_nameplate_mw":{"correct":answer["excluded_nameplate_mw"],"naive":0.0,"tol":0.05,"context":"MW"},"status_groups":{"correct":len(by_status),"naive":1,"tol":0,"context":"statuses"}}
print(json.dumps({"task_id":"us_power_sector.11","answer":answer,"cross_check":"status-group population and complement","fingerprints":fingerprints},sort_keys=True,separators=(",",":")))
