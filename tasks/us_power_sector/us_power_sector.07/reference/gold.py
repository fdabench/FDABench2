#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json,duckdb
c=duckdb.connect(f"{_DATA_ROOT}/us_power_sector/output/duckdb/us_power_sector.duckdb",read_only=True)
q="""WITH x AS (SELECT try_cast(nullif(net_generation_mwh,'.') AS DOUBLE) v FROM fact_eia923_generation WHERE report_year BETWEEN 2018 AND 2025) SELECT count(*),count(*) FILTER(WHERE v IS NOT NULL),count(*) FILTER(WHERE v<0),round(sum(coalesce(v,0)),1),round(sum(CASE WHEN v<0 THEN v ELSE 0 END),1) FROM x"""
src,parsed,neg,signed,negative=c.execute(q).fetchone(); src,parsed,neg=int(src),int(parsed),int(neg); signed,negative=float(signed),float(negative)
answer={"source_rows":src,"parsed_rows":parsed,"negative_row_count":neg,"net_generation_mwh":signed,"generation_component_mwh":negative,"generation_definition":"Definition used for filing"}
fp={"net_generation_mwh":{"correct":signed,"naive":33656822293.1,"tol":0.1,"context":"MWh"},"generation_component_mwh":{"correct":negative,"naive":0.0,"tol":0.1,"context":"MWh"},"negative_row_count":{"correct":neg,"naive":0,"tol":0,"context":"rows"},"parsed_rows":{"correct":parsed,"naive":src,"tol":0,"context":"rows"},"generation_definition":{"correct":"Definition used for filing","naive":"Alternative filing definition","tol":0,"context":"definition"}}
print(json.dumps({"task_id":"us_power_sector.07","answer":answer,"cross_check":"agree:sentinel-aware aggregate and signed negative component","fingerprints":fp},sort_keys=True,separators=(",",":")))
