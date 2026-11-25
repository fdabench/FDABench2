#!/usr/bin/env python3
import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json, os
import duckdb
TASK_ID='us_respiratory_surveillance.g8f_rs-r1-04_generalized'
DB=f'{_DATA_ROOT}/us_respiratory_surveillance/output/duckdb/us_respiratory_surveillance.duckdb'
con=duckdb.connect(DB,read_only=True)
rows=con.execute("""
SELECT source_id, pathogen_code, dose_class, COUNT(*) AS n,
       COUNT(try_cast(coverage_pct AS DOUBLE)) AS usable,
       AVG(try_cast(coverage_pct AS DOUBLE)) AS mean
FROM fact_vaccination_coverage_weekly_2
WHERE state_code='US' AND mmwr_year=2025 AND CAST(mmwr_week AS INTEGER)=43
  AND season_label='2025-2026'
GROUP BY 1,2,3 ORDER BY 1,2,3
""").fetchall()
groups=[{'source_id':r[0],'pathogen_code':r[1],'dose_class':r[2],'rows':int(r[3]),'usable_coverage_rows':int(r[4]),'mean_coverage_pct':round(float(r[5]),6) if r[5] is not None else None} for r in rows]
raw=sum(x['rows'] for x in groups); usable=sum(x['usable_coverage_rows'] for x in groups)
unfiltered=con.execute("SELECT COUNT(*) FROM fact_vaccination_coverage_weekly_2 WHERE state_code='US' AND mmwr_year=2025 AND CAST(mmwr_week AS INTEGER)=43").fetchone()[0]
assert raw==75 and usable==75 and unfiltered==75
answer={'groups':groups,'group_count':len(groups),'raw_rows':raw,'usable_rows':usable,'missing_coverage_rows':raw-usable,'source_count':len({g['source_id'] for g in groups})}
fingerprints={'group_count':{'correct':len(groups),'naive':1,'tol':0,'context':'source/pathogen/dose groups'},'raw_rows':{'correct':raw,'naive':1,'tol':0,'context':'seasonal vaccination rows'},'usable_rows':{'correct':usable,'naive':1,'tol':0,'context':'usable coverage rows'}}
print(json.dumps({'task_id':TASK_ID,'answer':answer,'cross_check':'agree:season-filtered SQL aggregation and source/pathogen/dose grouping','fingerprints':fingerprints},sort_keys=True,separators=(',',':')))
