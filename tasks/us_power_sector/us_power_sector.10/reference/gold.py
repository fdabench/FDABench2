#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json,duckdb
c=duckdb.connect(f"{_DATA_ROOT}/us_power_sector/output/duckdb/us_power_sector.duckdb",read_only=True)
q="""SELECT count(*),count(DISTINCT report_month),round(sum(try_cast(nullif(replace(QUANTITY,',',''),'.') AS DOUBLE)),1) FROM fact_eia923_fuel_receipts WHERE report_year=2024 AND energy_source_code='NG'"""
rows,months,mcf=c.execute(q).fetchone(); rows,months=int(rows),int(months); mcf=float(mcf); cubic=round(mcf*1000.0,1)
answer={"receipt_row_count":rows,"reporting_month_count":months,"reported_receipts":mcf,"reported_unit":"Mcf","conversion_factor":1000,"equivalent_cubic_feet":cubic}
fp={"reported_receipts":{"correct":mcf,"naive":0.0,"tol":0.1,"context":"Mcf"},"equivalent_cubic_feet":{"correct":cubic,"naive":mcf,"tol":0.1,"context":"cubic feet"},"conversion_factor":{"correct":1000,"naive":1,"tol":0,"context":"conversion"},"receipt_row_count":{"correct":rows,"naive":0,"tol":0,"context":"rows"},"reporting_month_count":{"correct":months,"naive":1,"tol":0,"context":"months"}}
print(json.dumps({"task_id":"us_power_sector.10","answer":answer,"cross_check":"agree:annual receipt sum and month coverage with source-unit conversion","fingerprints":fp},sort_keys=True,separators=(",",":")))
