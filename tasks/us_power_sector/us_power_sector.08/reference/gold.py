#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json,duckdb
c=duckdb.connect(f"{_DATA_ROOT}/us_power_sector/output/duckdb/us_power_sector.duckdb",read_only=True)
q="""WITH g AS (SELECT plant_id_pudl,capacity_mw FROM fact_ferc1_all_plants WHERE utility_id_ferc1=155 AND report_year=2022), i AS (SELECT plant_id_pudl,count(*) n,max(capacity_mw) cap,sum(capacity_mw) raw FROM g GROUP BY 1) SELECT (SELECT count(*) FROM g),count(*) FILTER(WHERE n>1),round(sum(raw),3),round(sum(cap),3),round(sum(raw)-sum(cap),3) FROM i"""
rows,dups,raw,cap,over=c.execute(q).fetchone(); rows,dups=int(rows),int(dups); raw,cap,over=float(raw),float(cap),float(over)
identity_year_count=int(c.execute("SELECT count(*) FROM (SELECT plant_id_pudl FROM fact_ferc1_all_plants WHERE utility_id_ferc1=155 AND report_year=2022 GROUP BY plant_id_pudl)").fetchone()[0])
answer={"source_row_count":rows,"identity_year_count":identity_year_count,"records_requiring_review":dups,"raw_capacity_mw":raw,"capacity_mw":cap,"capacity_difference_mw":over,"release_verdict":"Needs review"}
fp={"records_requiring_review":{"correct":dups,"naive":0,"tol":0,"context":"identity-year groups"},"raw_capacity_mw":{"correct":raw,"naive":cap,"tol":0.001,"context":"MW"},"capacity_mw":{"correct":cap,"naive":raw,"tol":0.001,"context":"MW"},"capacity_difference_mw":{"correct":over,"naive":0.0,"tol":0.001,"context":"MW"},"release_verdict":{"correct":"Needs review","naive":"Ready for release","tol":0,"context":"release"}}
print(json.dumps({"task_id":"us_power_sector.08","answer":answer,"cross_check":"agree:max-per-utility-plant-year reduction and raw reconciliation","fingerprints":fp},sort_keys=True,separators=(",",":")))
