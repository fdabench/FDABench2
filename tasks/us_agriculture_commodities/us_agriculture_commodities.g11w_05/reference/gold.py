import os
_DATA_ROOT = os.environ.get("DATA_ROOT", "/data")
import json
import duckdb

DB = f"{_DATA_ROOT}/us_agriculture_commodities/output/duckdb/us_agriculture_commodities.duckdb"

with duckdb.connect(DB, read_only=True) as c:
    rows = c.execute("""SELECT domain_desc, domaincat_desc, Value
        FROM fact_nass_annual_production
        WHERE commodity_desc='SOYBEANS' AND location_desc='IOWA' AND year=2024
          AND statisticcat_desc='AREA PLANTED' AND unit_desc='PCT BY SIZE GROUP'
          AND reference_period_desc='YEAR'
        ORDER BY domain_desc, domaincat_desc""").fetchall()
assert rows
from collections import defaultdict
groups = defaultdict(list)
for domain, category, value in rows:
    groups[domain].append((category,float(value)))
answer = {
    'domain_category_highlights':[{'domain':d,'category':cat,'percentage':v} for d in sorted(groups) for cat,v in groups[d]],
    'highest_percentage_by_domain':[{'domain':d,'percentage':max(v for _,v in groups[d])} for d in sorted(groups)],
    'domain_count':len(groups), 'source_row_count':len(rows),
}
fingerprints = {k:{'correct':v,'naive':None,'tol':0} for k,v in answer.items()}
fingerprints['source_row_count']['naive'] = len(groups)

print(json.dumps({"task_id": "us_agriculture_commodities.g11w_05", "answer": answer, "fingerprints": fingerprints}, sort_keys=True))
