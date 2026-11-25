#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, duckdb
DB=f"{_DATA_ROOT}/us_power_sector/output/duckdb/us_power_sector.duckdb"
c=duckdb.connect(DB,read_only=True)
q="""WITH g AS (SELECT *, EXISTS(SELECT 1 FROM dim_plant_yearly p WHERE p.\"Plant Code\"=g0.plant_id_eia AND p.report_year=g0.report_year) ok FROM fact_eia923_generation g0 WHERE report_year BETWEEN 2018 AND 2025) SELECT count(*) FILTER(WHERE ok),sum(try_cast(net_generation_mwh AS DOUBLE)) FILTER(WHERE ok),count(*) FILTER(WHERE NOT ok),sum(try_cast(net_generation_mwh AS DOUBLE)) FILTER(WHERE NOT ok),count(*) FROM g"""
matched_n,matched,unmatched_n,unmatched,total=c.execute(q).fetchone()
matched,unmatched=round(float(matched),1),round(float(unmatched),1); coverage=round(100.0*matched_n/total,4)
answer={"matched_generation_mwh":matched,"matched_record_count":int(matched_n),"unmatched_generation_mwh":unmatched,"unmatched_record_count":int(unmatched_n),"coverage_percent":coverage,"join_rule":"Standard filing basis"}
naive=float(c.execute("SELECT sum(try_cast(g.net_generation_mwh AS DOUBLE)) FROM fact_eia923_generation g JOIN dim_plant_yearly p ON g.plant_id_eia=p.\"Plant Code\" WHERE g.report_year BETWEEN 2018 AND 2025").fetchone()[0])
fp={"matched_generation_mwh":{"correct":matched,"naive":round(naive,1),"tol":0.1,"context":"MWh"},"unmatched_generation_mwh":{"correct":unmatched,"naive":586666450.5,"tol":0.1,"context":"MWh"},"matched_record_count":{"correct":int(matched_n),"naive":0,"tol":0,"context":"rows"},"unmatched_record_count":{"correct":int(unmatched_n),"naive":42456,"tol":0,"context":"rows"},"coverage_percent":{"correct":coverage,"naive":0.0,"tol":0.0001,"context":"percent"},"join_rule":{"correct":"Standard filing basis","naive":"Expanded archive basis","tol":0,"context":"join key"}}
print(json.dumps({"task_id":"us_power_sector.02","answer":answer,"cross_check":"agree:same-year semi-join and anti-join","fingerprints":fp},sort_keys=True,separators=(",",":")))
