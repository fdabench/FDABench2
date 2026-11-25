import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb

DB = f"{_DATA_ROOT}/us_agriculture_commodities/output/duckdb/us_agriculture_commodities.duckdb"

with duckdb.connect(DB, read_only=True) as c:
    rows = c.execute("""
        WITH acreage AS (
            SELECT commodity_desc, location_desc, year, Value AS acres
            FROM fact_nass_annual_production
            WHERE unit_desc='ACRES' AND statisticcat_desc='AREA PLANTED'
              AND reference_period_desc='YEAR - JUN ACREAGE' AND domain_desc='TOTAL'
              AND domaincat_desc='NOT SPECIFIED'
        )
        SELECT p.domain_desc, p.domaincat_desc, p.Value, a.acres
        FROM fact_nass_annual_production p JOIN acreage a
          USING (commodity_desc, location_desc, year)
        WHERE p.commodity_desc='CORN' AND p.location_desc='IOWA' AND p.year=2024
          AND p.statisticcat_desc='AREA PLANTED' AND p.unit_desc='PCT BY SIZE GROUP'
          AND p.reference_period_desc='YEAR'
          AND p.domain_desc IN ('ROW WIDTH','PLANT POPULATION')
        ORDER BY p.domain_desc, p.domaincat_desc
    """).fetchall()
assert rows and len({(r[0],r[1]) for r in rows})==len(rows)
from collections import defaultdict
groups = defaultdict(list)
for domain, category, percent, acres in rows:
    groups[domain].append((category,percent*acres/100))
answer = {
    'category_acreage':[{'domain':d,'category':cat,'acres':round(v)} for d in sorted(groups) for cat,v in groups[d]],
    'domain_acreage':[{'domain':d,'acres':round(sum(v for _,v in groups[d])),'category_count':len(groups[d])} for d in sorted(groups)],
    'category_count':len(rows), 'planning_acres':round(rows[0][3]),
}
fingerprints = {k:{'correct':v,'naive':None,'tol':0} for k,v in answer.items()}
fingerprints['category_count']['naive'] = len(groups)
fingerprints['category_acreage']['naive'] = [{'domain':d,'category':max(groups[d],key=lambda x:x[1])[0],'acres':round(max(v for _,v in groups[d]))} for d in sorted(groups)]

print(json.dumps({"task_id": "us_agriculture_commodities.g11w_06", "answer": answer, "fingerprints": fingerprints}, sort_keys=True))
